"""Expense management, CSV import/export, Excel/PDF reports, and receipt attachments."""

import csv
import io
import math
import os
import re
from datetime import date, datetime
from typing import Any, Optional

from docx import Document as DocxDocument
from flask import current_app
from fpdf import FPDF
from fpdf.enums import XPos, YPos
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from pypdf import PdfReader

from models import db
from models.attachment import Attachment
from models.expense import Expense
from models.user import User
from repositories.category_tag_repository import CategoryTagRepository
from repositories.expense_repository import ExpenseRepository
from services.budget_service import BudgetService
from services.category_tag_service import CategoryTagService
from utils.cache import invalidate_user_cache
from utils.finance import (
    convert_from_usd,
    convert_to_usd,
    get_current_rates,
    local_now,
    round_money,
    sanitize_spreadsheet_cell,
)
from utils.security import process_and_save_receipt


def _latin1_safe(text: Any) -> str:
    if text is None:
        return ''
    return str(text).encode('latin-1', 'replace').decode('latin-1')


SUPPORTED_IMPORT_EXTENSIONS = ('.csv', '.tsv', '.txt', '.xlsx', '.xlsm', '.docx', '.pdf')

_DATE_HEADER_NAMES = {
    'date', 'txn date', 'transaction date', 'posting date', 'value date',
    'spent on', 'expense date', 'day',
}
_CATEGORY_HEADER_NAMES = {'category', 'cat', 'expense category', 'type', 'group'}
_DESC_HEADER_NAMES = {
    'description', 'desc', 'merchant', 'payee', 'particulars',
    'narration', 'details', 'memo', 'note', 'notes', 'item',
}
_AMOUNT_HEADER_NAMES = {
    'amount', 'debit', 'withdrawal', 'spent', 'expense',
    'outflow', 'total', 'value', 'amt',
}
_CREDIT_HEADER_NAMES = {'credit', 'deposit', 'inflow'}
_CURRENCY_HEADER_NAMES = {'currency', 'cur', 'ccy', 'curr'}
_PAYMENT_HEADER_NAMES = {'payment method', 'payment', 'method', 'mode', 'account'}
_SUMMARY_HEADER_KEYWORDS = {
    'budget', 'actual', 'difference', 'variance', '% of total',
    '% of total spend', 'status', 'remaining', 'limit',
}
_FOOTER_LABELS = {'total', 'grand total', 'subtotal', 'sub total', 'end of statement'}
_DATE_FORMATS = (
    '%Y-%m-%d',
    '%Y/%m/%d',
    '%d/%m/%Y',
    '%d-%m-%Y',
    '%m/%d/%Y',
    '%m-%d-%Y',
    '%d %b %Y',
    '%d-%b-%Y',
    '%d %B %Y',
    '%b %d, %Y',
    '%B %d, %Y',
)
_PDF_ROW_RE = re.compile(
    r'^(?:\d+\s+)?'
    r'(\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{4}|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})'
    r'\s+(.+?)\s+'
    r'(?:[₹$€£¥]\s*)?([\d,]+(?:\.\d{1,2})?)'
    r'(?:\s+([A-Za-z]{3}))?$'
)


def _decode_text_bytes(raw_bytes: bytes) -> str:
    try:
        return raw_bytes.decode('utf-8-sig')
    except UnicodeDecodeError:
        return raw_bytes.decode('latin-1')


def _sniff_delimiter(text: str, ext: str) -> str:
    if ext == '.tsv':
        return '\t'
    sample_lines = [ln for ln in text.splitlines()[:25] if ln.strip()]
    best_delim = ','
    best_score = 0
    for delim in (',', '\t', ';', '|'):
        counts = [ln.count(delim) for ln in sample_lines if ln.count(delim) > 0]
        if counts and sum(counts) > best_score:
            best_score = sum(counts)
            best_delim = delim
    return best_delim


def _parse_text_lines_to_rows(text: str, ext: str = '.txt') -> list[list[str]]:
    lines = [ln.rstrip('\r\n') for ln in text.splitlines() if ln.strip()]
    if not lines:
        return []
    if ext in ('.csv', '.tsv'):
        delim = _sniff_delimiter(text, ext)
        return list(csv.reader(io.StringIO(text, newline=None), delimiter=delim))

    rows: list[list[str]] = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if ext == '.pdf' and re.match(r'^page\s+\d+\b', stripped, re.IGNORECASE):
            continue
        if any(sep in stripped for sep in ('\t', '|', ';')) or (stripped.count(',') >= 2 and not _PDF_ROW_RE.match(stripped)):
            delim = _sniff_delimiter(stripped, ext)
            parsed = next(csv.reader([stripped], delimiter=delim))
            if len([c for c in parsed if c.strip()]) >= 3:
                rows.append(parsed)
            continue
        parts = [p.strip() for p in re.split(r'\s{2,}', stripped) if p.strip()]
        if len(parts) >= 3:
            rows.append(parts)
            continue
        pdf_match = _PDF_ROW_RE.match(stripped)
        if pdf_match:
            d_str, mid_text, amt_str, cur_str = pdf_match.groups()
            tokens = mid_text.strip().split(None, 1)
            cat = tokens[0]
            desc = tokens[1] if len(tokens) > 1 else ''
            row = [d_str, cat, desc, amt_str]
            if cur_str:
                row.append(cur_str)
            rows.append(row)
        elif re.search(r'(?:amounts?\s+in|currency[:\s]+|(?:amount|total)\s*\()', stripped, re.IGNORECASE):
            rows.append([stripped])
    return rows


def _extract_rows_from_document(raw_bytes: bytes, filename: str) -> list[list[str]]:
    if not raw_bytes:
        raise ValueError('Uploaded file is empty.')
    ext = os.path.splitext((filename or '').lower())[1] or '.csv'

    if ext in ('.csv', '.tsv'):
        text = _decode_text_bytes(raw_bytes)
        delim = _sniff_delimiter(text, ext)
        return list(csv.reader(io.StringIO(text, newline=None), delimiter=delim))

    if ext == '.txt':
        return _parse_text_lines_to_rows(_decode_text_bytes(raw_bytes), '.txt')

    if ext in ('.xlsx', '.xlsm'):
        try:
            wb = load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
        except Exception as exc:
            raise ValueError('Invalid or corrupted Excel workbook.') from exc
        try:
            rows: list[list[str]] = []
            for sheet in wb.worksheets:
                for row in sheet.iter_rows(values_only=True):
                    formatted: list[str] = []
                    for cell in row:
                        if cell is None:
                            formatted.append('')
                        elif isinstance(cell, (datetime, date)):
                            formatted.append(cell.strftime('%Y-%m-%d'))
                        else:
                            formatted.append(str(cell).strip())
                    if any(formatted):
                        rows.append(formatted)
            return rows
        finally:
            wb.close()

    if ext == '.docx':
        try:
            doc = DocxDocument(io.BytesIO(raw_bytes))
        except Exception as exc:
            raise ValueError('Invalid or corrupted Word (.docx) document.') from exc
        rows = []
        para_text = '\n'.join(p.text for p in doc.paragraphs if p.text and p.text.strip())
        if para_text:
            rows.extend(_parse_text_lines_to_rows(para_text, '.txt'))
        for table in doc.tables:
            for tr in table.rows:
                vals = [cell.text.strip() for cell in tr.cells]
                if any(vals):
                    rows.append(vals)
        return rows

    if ext == '.pdf':
        try:
            reader = PdfReader(io.BytesIO(raw_bytes))
            if reader.is_encrypted and reader.decrypt('') == 0:
                raise ValueError('Encrypted PDF files cannot be imported. Export an unlocked PDF or CSV.')
            page_texts = [page.extract_text() or '' for page in reader.pages]
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError('Invalid or unreadable PDF file.') from exc
        return _parse_text_lines_to_rows('\n'.join(page_texts), '.pdf')

    raise ValueError(f"Unsupported file format '{ext or 'unknown'}'.")


def _extract_currency_from_header(col_name: str, supported_rates: dict[str, float]) -> Optional[str]:
    m = re.search(r'\b(USD|EUR|GBP|INR|JPY|AUD|CAD|CNY)\b', col_name.upper())
    if m and m.group(1) in supported_rates:
        return m.group(1)
    return None


def _detect_document_currency(rows: list[list[str]], supported_rates: dict[str, float]) -> Optional[str]:
    for row in rows[:20]:
        joined = ' '.join(c.strip() for c in row if c and c.strip())
        if not joined:
            continue
        m = re.search(
            r'(?:amounts?\s+in|currency[:\s]+|(?:amount|total)\s*\()\s*(USD|EUR|GBP|INR|JPY|AUD|CAD|CNY)\b',
            joined,
            re.IGNORECASE,
        )
        if m and m.group(1).upper() in supported_rates:
            return m.group(1).upper()
    return None


def _classify_transaction_header(
    row: list[str], supported_rates: dict[str, float]
) -> Optional[dict[str, Any]]:
    norm = [c.strip().lower() for c in row]
    mapping: dict[str, Any] = {'currency_hint': None}
    for idx, col in enumerate(norm):
        if not col:
            continue
        if col in _DATE_HEADER_NAMES and 'date' not in mapping:
            mapping['date'] = idx
        elif col in _CATEGORY_HEADER_NAMES and 'category' not in mapping:
            mapping['category'] = idx
        elif col in _DESC_HEADER_NAMES and 'description' not in mapping:
            mapping['description'] = idx
        elif (col == 'original amount' or col.startswith('original amount')) and 'original_amount' not in mapping:
            mapping['original_amount'] = idx
            mapping['currency_hint'] = mapping['currency_hint'] or _extract_currency_from_header(row[idx], supported_rates)
        elif (col in _AMOUNT_HEADER_NAMES or col.startswith('amount') or col.startswith('debit')) and 'amount' not in mapping:
            mapping['amount'] = idx
            mapping['currency_hint'] = mapping['currency_hint'] or _extract_currency_from_header(row[idx], supported_rates)
        elif col in _CREDIT_HEADER_NAMES and 'credit' not in mapping:
            mapping['credit'] = idx
        elif col in _CURRENCY_HEADER_NAMES and 'currency' not in mapping:
            mapping['currency'] = idx
        elif col in _PAYMENT_HEADER_NAMES and 'payment_method' not in mapping:
            mapping['payment_method'] = idx

    has_amt = 'amount' in mapping or 'original_amount' in mapping
    if 'date' in mapping and has_amt:
        return mapping
    return None


def _is_summary_header_row(row: list[str]) -> bool:
    norm = [c.strip().lower() for c in row if c and c.strip()]
    if len(norm) < 2:
        return False
    if any(col in _DATE_HEADER_NAMES for col in norm):
        return False
    summary_hits = sum(1 for col in norm if col in _SUMMARY_HEADER_KEYWORDS or col.startswith('%'))
    return summary_hits >= 2


def _parse_statement_date(date_str: str) -> date:
    cleaned = date_str.strip()
    if not cleaned:
        raise ValueError('Missing date')
    iso_head = cleaned.split('T', 1)[0].split(' ', 1)[0] if re.match(r'^\d{4}-\d{2}-\d{2}[T\s]', cleaned) else cleaned
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(iso_head, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Invalid date '{date_str}' (expected YYYY-MM-DD)")


def _parse_statement_amount(val: Any) -> float:
    cleaned = str(val or '')
    cleaned = re.sub(r'\b(?:USD|EUR|GBP|INR|JPY|AUD|CAD|CNY|RS\.?)\b', '', cleaned, flags=re.IGNORECASE)
    for sym in ('$', '€', '£', '₹', '¥', ','):
        cleaned = cleaned.replace(sym, '')
    cleaned = cleaned.strip()
    num = float(cleaned)
    if not math.isfinite(num):
        raise ValueError('Amount must be a finite number')
    return num


class PDFExpensesReport(FPDF):
    """Custom PDF report generator."""

    def header(self) -> None:
        self.set_fill_color(11, 110, 110)
        self.rect(0, 0, 210, 35, 'F')
        self.set_text_color(255, 255, 255)
        self.set_font("Helvetica", 'B', 16)
        self.cell(0, 15, "EXPENSE TRACKER REPORT", new_x=XPos.LMARGIN, new_y=YPos.NEXT, align='C')
        self.set_font("Helvetica", '', 10)
        self.cell(
            0,
            5,
            f"Financial Ledger - Generated on {local_now().strftime('%Y-%m-%d')}",
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
            align='C',
        )
        self.ln(12)

    def footer(self) -> None:
        self.set_y(-15)
        self.set_font("Helvetica", 'I', 8)
        self.set_text_color(128, 128, 128)
        self.cell(0, 10, f"Page {self.page_no()} | Generated securely by Expense Tracker", align='C')


class ExpenseService:
    @staticmethod
    def serialize_expense(exp: Expense, target_currency: str, rates: dict[str, float]) -> dict[str, Any]:
        orig_amt = exp.original_amount if exp.original_amount > 0 else exp.amount
        disp_amt = exp.amount_in(target_currency, rates)
        return {
            'id': exp.id,
            'amount': round_money(disp_amt),
            'original_amount': round_money(orig_amt),
            'currency': exp.currency or target_currency,
            'base_amount_usd': round_money(exp.base_amount_usd, 4),
            'exchange_rate': exp.exchange_rate,
            'category': exp.category,
            'description': exp.description or '',
            'date': exp.date.strftime('%Y-%m-%d'),
            'recurring_id': exp.recurring_id,
            'tags': [t.to_dict() for t in (exp.tags or [])],
            'attachments': [a.to_dict() for a in (exp.attachments or [])],
            'created_at': exp.created_at.strftime('%Y-%m-%d %H:%M:%S') if exp.created_at else None,
        }

    @staticmethod
    def create_expense(
        user: User,
        amount: float,
        currency: Optional[str],
        category: str,
        description: str,
        exp_date: date,
        tag_names: Optional[list[str]] = None,
        recurring_id: Optional[int] = None,
        notify_budget: bool = True,
    ) -> tuple[Expense, Optional[dict[str, Any]]]:
        rates = get_current_rates()
        exp_currency = (currency or user.currency).upper()
        if exp_currency not in rates:
            exp_currency = user.currency
        resolved_category = CategoryTagService.resolve_valid_category(user.id, category)
        entry_rate = float(rates.get(exp_currency, 1.0))
        base_usd = convert_to_usd(amount, exp_currency, rates)
        disp_amt = convert_from_usd(base_usd, user.currency, rates)

        expense = Expense(
            original_amount=float(amount),
            currency=exp_currency,
            exchange_rate=entry_rate,
            base_amount_usd=base_usd,
            amount=disp_amt,
            category=resolved_category,
            description=(description or '').strip()[:255],
            date=exp_date,
            user_id=user.id,
            recurring_id=recurring_id,
        )
        if tag_names:
            expense.tags = CategoryTagRepository.get_or_create_tags(user.id, tag_names)

        saved = ExpenseRepository.save(expense)
        invalidate_user_cache(user.id)

        overrun = None
        if notify_budget:
            overrun = BudgetService.evaluate_overrun(
                user, resolved_category, exp_date.month, exp_date.year, rates=rates
            )
        return saved, overrun

    @staticmethod
    def update_expense(
        user: User,
        expense_id: int,
        amount: Optional[float] = None,
        currency: Optional[str] = None,
        category: Optional[str] = None,
        description: Optional[str] = None,
        exp_date: Optional[date] = None,
        tag_names: Optional[list[str]] = None,
    ) -> tuple[Expense, Optional[dict[str, Any]]]:
        expense = ExpenseRepository.get_for_user(expense_id, user.id)
        if not expense:
            raise LookupError('Expense not found.')

        rates = get_current_rates()
        orig_amt = amount if amount is not None else (
            expense.original_amount if expense.original_amount > 0 else expense.amount
        )
        exp_currency = (currency or expense.currency or user.currency).upper()
        if exp_currency not in rates:
            exp_currency = expense.currency or user.currency
        entry_rate = float(rates.get(exp_currency, 1.0))
        base_usd = convert_to_usd(orig_amt, exp_currency, rates)

        expense.original_amount = float(orig_amt)
        expense.currency = exp_currency
        expense.exchange_rate = entry_rate
        expense.base_amount_usd = base_usd
        expense.amount = convert_from_usd(base_usd, user.currency, rates)

        if category is not None:
            expense.category = CategoryTagService.resolve_valid_category(user.id, category)
        if description is not None:
            expense.description = description.strip()[:255]
        if exp_date is not None:
            expense.date = exp_date
        if tag_names is not None:
            expense.tags = CategoryTagRepository.get_or_create_tags(user.id, tag_names)

        saved = ExpenseRepository.save(expense)
        invalidate_user_cache(user.id)
        overrun = BudgetService.evaluate_overrun(
            user, saved.category, saved.date.month, saved.date.year, rates=rates
        )
        return saved, overrun

    @staticmethod
    def delete_expense(user: User, expense_id: int) -> None:
        expense = ExpenseRepository.get_for_user(expense_id, user.id)
        if not expense:
            raise LookupError('Expense not found.')
        upload_dir = current_app.config.get('RECEIPT_UPLOAD_DIR', '')
        for att in list(expense.attachments or []):
            if upload_dir and att.stored_filename:
                p = os.path.join(upload_dir, os.path.basename(att.stored_filename))
                if os.path.isfile(p):
                    os.remove(p)
        ExpenseRepository.delete(expense)
        invalidate_user_cache(user.id)

    @staticmethod
    def attach_receipt(user: User, expense_id: int, file_storage: Any) -> Attachment:
        expense = ExpenseRepository.get_for_user(expense_id, user.id)
        if not expense:
            raise LookupError('Expense not found.')
        meta = process_and_save_receipt(
            file_storage,
            current_app.config['RECEIPT_UPLOAD_DIR'],
            int(current_app.config.get('RECEIPT_MAX_BYTES', 5 * 1024 * 1024)),
        )
        att = Attachment(
            expense_id=expense.id,
            user_id=user.id,
            stored_filename=meta['stored_filename'],
            original_filename=meta['original_filename'],
            content_type=meta['content_type'],
            size_bytes=meta['size_bytes'],
        )
        saved = ExpenseRepository.save_attachment(att)
        invalidate_user_cache(user.id)
        return saved

    @staticmethod
    def delete_receipt(user: User, expense_id: int, attachment_id: int) -> None:
        att = ExpenseRepository.get_attachment_for_user(attachment_id, expense_id, user.id)
        if not att:
            raise LookupError('Receipt attachment not found.')
        upload_dir = current_app.config.get('RECEIPT_UPLOAD_DIR', '')
        if upload_dir and att.stored_filename:
            p = os.path.join(upload_dir, os.path.basename(att.stored_filename))
            if os.path.isfile(p):
                os.remove(p)
        ExpenseRepository.delete_attachment(att)
        invalidate_user_cache(user.id)

    @staticmethod
    def import_statement_bytes(
        user: User,
        raw_bytes: bytes,
        filename: str = 'import.csv',
    ) -> tuple[int, list[dict[str, Any]]]:
        """Parses CSV/TSV/TXT/Excel/Word/PDF statements and returns (imported_count, row_errors)."""
        rates = get_current_rates()
        row_errors: list[dict[str, Any]] = []
        rows = _extract_rows_from_document(raw_bytes, filename)
        if not rows:
            raise ValueError('Uploaded file contains no readable rows.')

        doc_default_currency = _detect_document_currency(rows, rates) or user.currency
        has_any_tx_header = any(_classify_transaction_header(r, rates) is not None for r in rows)
        has_any_structured_row = has_any_tx_header or any(len([c for c in r if c.strip()]) >= 3 for r in rows)

        header_map: Optional[dict[str, Any]] = None
        in_summary_section = False
        imported_count = 0

        for idx, row in enumerate(rows):
            row_num = idx + 1
            if not row or all(not c.strip() for c in row):
                continue

            detected_header = _classify_transaction_header(row, rates)
            if detected_header is not None:
                header_map = detected_header
                in_summary_section = False
                continue

            if _is_summary_header_row(row):
                in_summary_section = True
                continue

            if in_summary_section:
                continue

            non_empty = [c.strip() for c in row if c and c.strip()]
            first_low = row[0].strip().lower() if row and row[0] else ''

            # Skip title banners, section headings ("Transactions"), PDF headers, and "TOTAL" summary lines
            if header_map is None and has_any_tx_header:
                continue
            if len(non_empty) == 1 and has_any_structured_row:
                # Single-cell lines inside multi-section docs (e.g., page headers / section labels)
                if not _PDF_ROW_RE.match(non_empty[0]) and first_low not in _FOOTER_LABELS:
                    # Preserve single-cell lines only when file is pure headerless malformed CSV
                    if has_any_tx_header or any(
                        tok in non_empty[0].lower()
                        for tok in ('report', 'ledger', 'generated on', 'page ', 'transactions', 'summary', 'amount (')
                    ) or ('date' in non_empty[0].lower() and 'amount' in non_empty[0].lower()):
                        continue
                elif first_low in _FOOTER_LABELS:
                    continue

            if header_map is not None and any(first_low == f or first_low.startswith(f + ' ') for f in _FOOTER_LABELS):
                continue

            try:
                if header_map is not None:
                    date_idx = header_map['date']
                    cat_idx = header_map.get('category')
                    desc_idx = header_map.get('description')
                    orig_amt_idx = header_map.get('original_amount')
                    amt_idx = header_map.get('amount')
                    credit_idx = header_map.get('credit')
                    cur_idx = header_map.get('currency')
                    pm_idx = header_map.get('payment_method')

                    date_str = row[date_idx].strip() if date_idx < len(row) else ''
                    category = row[cat_idx].strip() if cat_idx is not None and cat_idx < len(row) else 'Others'
                    desc = row[desc_idx].strip() if desc_idx is not None and desc_idx < len(row) else ''
                    payment_method = row[pm_idx].strip() if pm_idx is not None and pm_idx < len(row) else ''
                    if payment_method and payment_method.lower() not in desc.lower():
                        desc = f"{desc} ({payment_method})" if desc else payment_method

                    raw_amt = None
                    if orig_amt_idx is not None and orig_amt_idx < len(row) and row[orig_amt_idx].strip():
                        raw_amt = row[orig_amt_idx]
                    elif amt_idx is not None and amt_idx < len(row):
                        raw_amt = row[amt_idx]

                    # Skip pure credit/deposit bank rows cleanly when Debit/Amount is empty and Credit > 0
                    if (raw_amt is None or not str(raw_amt).strip()) and credit_idx is not None and credit_idx < len(row):
                        if row[credit_idx].strip():
                            continue

                    if not date_str:
                        raise ValueError('Missing date')
                    if raw_amt is None or not str(raw_amt).strip():
                        raise ValueError('Missing amount')

                    original_amount = _parse_statement_amount(raw_amt)
                    expense_currency = (
                        row[cur_idx].strip().upper()
                        if cur_idx is not None and cur_idx < len(row) and row[cur_idx].strip()
                        else (header_map.get('currency_hint') or doc_default_currency)
                    )
                else:
                    if len(row) < 3:
                        raise ValueError('Expected at least 3 columns (Date, Category, Amount)')
                    date_str = row[0].strip()
                    category = row[1].strip()
                    if len(row) >= 4:
                        desc = row[2].strip()
                        original_amount = _parse_statement_amount(row[3])
                    else:
                        desc = ''
                        original_amount = _parse_statement_amount(row[2])
                    expense_currency = (
                        row[4].strip().upper()
                        if len(row) >= 5 and row[4].strip()
                        else doc_default_currency
                    )

                if original_amount <= 0 or original_amount > 1_000_000_000.0:
                    raise ValueError('Amount must be greater than zero and up to 1,000,000,000')
                if expense_currency not in rates:
                    raise ValueError(f"Unsupported currency '{expense_currency}'")

                expense_date = _parse_statement_date(date_str)
                resolved_category = CategoryTagService.resolve_valid_category(user.id, category)
                entry_rate = float(rates.get(expense_currency, 1.0))
                base_usd = convert_to_usd(original_amount, expense_currency, rates)
                converted_user = convert_from_usd(base_usd, user.currency, rates)

                db.session.add(
                    Expense(
                        original_amount=original_amount,
                        currency=expense_currency,
                        exchange_rate=entry_rate,
                        base_amount_usd=base_usd,
                        amount=converted_user,
                        category=resolved_category,
                        description=desc[:255],
                        date=expense_date,
                        user_id=user.id,
                    )
                )
                imported_count += 1
            except Exception as row_exc:
                if len(row_errors) < 50:
                    row_errors.append({'row': row_num, 'reason': str(row_exc)})
                continue

        db.session.commit()
        if imported_count > 0:
            invalidate_user_cache(user.id)
        return imported_count, row_errors

    @staticmethod
    def import_csv_bytes(user: User, raw_bytes: bytes) -> tuple[int, list[dict[str, Any]]]:
        """Backward-compatible CSV import wrapper delegating to import_statement_bytes."""
        return ExpenseService.import_statement_bytes(user, raw_bytes, filename='import.csv')

    @staticmethod
    def build_csv_export(user: User, expenses: list[Expense], rates: dict[str, float]) -> str:
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            'ID',
            'Date',
            'Category',
            'Description',
            'Original Amount',
            'Currency',
            f'Amount ({user.currency})',
            'Created At',
        ])
        for exp in expenses:
            orig_amt = exp.original_amount if exp.original_amount > 0 else exp.amount
            disp_amt = exp.amount_in(user.currency, rates)
            writer.writerow([
                exp.id,
                exp.date.strftime('%Y-%m-%d'),
                sanitize_spreadsheet_cell(exp.category),
                sanitize_spreadsheet_cell(exp.description or ''),
                round_money(orig_amt),
                sanitize_spreadsheet_cell(exp.currency or user.currency),
                round_money(disp_amt),
                exp.created_at.strftime('%Y-%m-%d %H:%M:%S') if exp.created_at else '',
            ])
        return output.getvalue()

    @staticmethod
    def build_excel_export(user: User, expenses: list[Expense], rates: dict[str, float]) -> io.BytesIO:
        wb = Workbook()
        ws = wb.active
        ws.title = "Expenses Summary"
        ws.views.sheetView[0].showGridLines = True

        headers = ['ID', 'Date', 'Category', 'Description', f'Amount ({user.currency})']
        ws.append(headers)

        header_fill = PatternFill(start_color="0B6E6E", end_color="0B6E6E", fill_type="solid")
        header_font = Font(name="Segoe UI", size=11, bold=True, color="FFFFFF")
        center_align = Alignment(horizontal="center", vertical="center")
        left_align = Alignment(horizontal="left", vertical="center")
        right_align = Alignment(horizontal="right", vertical="center")
        border_side = Side(border_style="thin", color="D1D5DB")
        thin_border = Border(left=border_side, right=border_side, top=border_side, bottom=border_side)

        for col_num in range(1, 6):
            cell = ws.cell(row=1, column=col_num)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = center_align
            cell.border = thin_border

        total_sum = 0.0
        currency_symbol_safe = user.currency_symbol.replace('$', '\\$')

        for r_idx, exp in enumerate(expenses, start=2):
            disp_amt = exp.amount_in(user.currency, rates)
            ws.append([
                exp.id,
                exp.date.strftime('%Y-%m-%d'),
                sanitize_spreadsheet_cell(exp.category),
                sanitize_spreadsheet_cell(exp.description or ''),
                round_money(disp_amt),
            ])
            total_sum += disp_amt
            ws.cell(row=r_idx, column=1).alignment = center_align
            ws.cell(row=r_idx, column=2).alignment = center_align
            ws.cell(row=r_idx, column=3).alignment = left_align
            ws.cell(row=r_idx, column=4).alignment = left_align
            amt_cell = ws.cell(row=r_idx, column=5)
            amt_cell.number_format = f'"{currency_symbol_safe}"#,##0.00'
            amt_cell.alignment = right_align
            for c_idx in range(1, 6):
                ws.cell(row=r_idx, column=c_idx).border = thin_border
                ws.cell(row=r_idx, column=c_idx).font = Font(name="Segoe UI", size=10)

        last_row = len(expenses) + 3
        ws.cell(row=last_row, column=4, value="Total Summary:").font = Font(name="Segoe UI", size=11, bold=True)
        ws.cell(row=last_row, column=4).alignment = right_align
        total_cell = ws.cell(row=last_row, column=5, value=round_money(total_sum))
        total_cell.font = Font(name="Segoe UI", size=11, bold=True, color="0B6E6E")
        total_cell.number_format = f'"{currency_symbol_safe}"#,##0.00'
        total_cell.alignment = right_align
        total_cell.border = Border(top=Side(style="thin", color="000000"), bottom=Side(style="double", color="000000"))

        for col in ws.columns:
            max_len = max(len(str(cell.value or '')) for cell in col)
            col_letter = col[0].column_letter
            ws.column_dimensions[col_letter].width = max(max_len + 3, 12)

        stream = io.BytesIO()
        wb.save(stream)
        stream.seek(0)
        return stream

    @staticmethod
    def build_pdf_export(user: User, expenses: list[Expense], rates: dict[str, float]) -> io.BytesIO:
        pdf = PDFExpensesReport()
        pdf.set_auto_page_break(auto=True, margin=20)
        pdf.add_page()
        pdf.set_font("Helvetica", '', 10)
        pdf.set_text_color(31, 41, 55)

        pdf.set_font("Helvetica", 'B', 12)
        pdf.cell(0, 8, _latin1_safe(f"Expense Ledger for: {user.username}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_font("Helvetica", '', 10)
        pdf.cell(0, 6, _latin1_safe(f"Email Account: {user.email}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.cell(0, 6, _latin1_safe(f"Bank Account: {user.bank_name or 'Primary Bank'}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.cell(0, 6, f"Total Transactions: {len(expenses)} records", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(5)

        def render_table_header() -> None:
            pdf.set_fill_color(243, 244, 246)
            pdf.set_text_color(31, 41, 55)
            pdf.set_font("Helvetica", 'B', 10)
            pdf.cell(15, 8, "ID", border=1, align='C', fill=True)
            pdf.cell(30, 8, "Date", border=1, align='C', fill=True)
            pdf.cell(38, 8, "Category", border=1, align='C', fill=True)
            pdf.cell(72, 8, "Description", border=1, align='L', fill=True)
            pdf.cell(35, 8, f"Amount ({user.currency})", border=1, align='R', fill=True)
            pdf.ln()

        render_table_header()
        pdf.set_font("Helvetica", '', 9)
        total_amount = 0.0
        for exp in expenses:
            if pdf.get_y() > 265:
                pdf.add_page()
                render_table_header()
                pdf.set_font("Helvetica", '', 9)
            disp_amt = exp.amount_in(user.currency, rates)
            total_amount += disp_amt
            desc = _latin1_safe(exp.description or '-')
            if len(desc) > 34:
                desc = desc[:31] + "..."
            pdf.cell(15, 7, str(exp.id), border=1, align='C')
            pdf.cell(30, 7, exp.date.strftime('%Y-%m-%d'), border=1, align='C')
            pdf.cell(38, 7, _latin1_safe(exp.category), border=1, align='C')
            pdf.cell(72, 7, desc, border=1, align='L')
            pdf.cell(35, 7, f"{disp_amt:,.2f} {user.currency}", border=1, align='R')
            pdf.ln()

        pdf.set_font("Helvetica", 'B', 10)
        pdf.cell(155, 8, "Total Expenditure Summarized:", border=1, align='R')
        pdf.set_text_color(11, 110, 110)
        pdf.cell(35, 8, f"{round_money(total_amount):,.2f} {user.currency}", border=1, align='R')

        pdf_output = pdf.output()
        if isinstance(pdf_output, str):
            pdf_output = pdf_output.encode('latin1')
        return io.BytesIO(pdf_output)
