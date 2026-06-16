"""
Excel Manager — Append-only, dedup-safe, styled.
Never replaces the file. Never deletes existing rows.
"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import List, Set, Tuple

import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

from config.settings import settings
from models.schemas import JobListing
from services.logger import log


COLUMNS = [
    "company_name", "company_website", "linkedin_company",
    "job_title", "job_url", "location", "remote_status",
    "salary", "tech_stack", "job_description", "requirements",
    "company_size", "industry", "hiring_manager", "contact_email",
    "fit_score", "fit_reason",
    "generated_outreach_subject", "generated_outreach_email",
    "date_found",
]

HEADER_FILL = PatternFill("solid", fgColor="1F3864")
HEADER_FONT = Font(name="Calibri", bold=True, color="FFFFFF", size=11)
SCORE_FILLS = {
    "high":   PatternFill("solid", fgColor="C6EFCE"),
    "medium": PatternFill("solid", fgColor="FFEB9C"),
    "low":    PatternFill("solid", fgColor="FFC7CE"),
}
ALT_ROW_FILL = PatternFill("solid", fgColor="F7F9FC")

COL_WIDTHS = {
    "company_name": 22, "company_website": 32, "linkedin_company": 32,
    "job_title": 32, "job_url": 45, "location": 20, "remote_status": 15,
    "salary": 20, "tech_stack": 38, "job_description": 65,
    "requirements": 52, "company_size": 14, "industry": 22,
    "hiring_manager": 24, "contact_email": 30,
    "fit_score": 10, "fit_reason": 48,
    "generated_outreach_subject": 42, "generated_outreach_email": 65,
    "date_found": 22,
}

WRAP_COLS = {"job_description", "requirements", "fit_reason",
             "generated_outreach_email", "tech_stack"}


class ExcelManager:
    def __init__(self, path: str | None = None):
        self.path = Path(path or settings.excel_output_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def load_existing_dedup_keys(self) -> Set[str]:
        if not self.path.exists():
            return set()
        try:
            df = pd.read_excel(self.path, engine="openpyxl", dtype=str)
            keys = set()
            for _, row in df.iterrows():
                k = self._row_dedup_key(row)
                if k:
                    keys.add(k)
            log.info("Loaded {} existing dedup keys", len(keys))
            return keys
        except Exception as e:
            log.error("Could not read existing Excel: {}", e)
            return set()

    def append_jobs(self, jobs: List[JobListing]) -> Tuple[int, int]:
        if not jobs:
            return 0, 0

        with self._lock:
            existing_keys = self.load_existing_dedup_keys()
            new_rows, skipped = [], 0

            for job in jobs:
                key = job.dedup_key()
                if key in existing_keys:
                    log.debug("Duplicate: {}", key[:70])
                    skipped += 1
                    continue
                existing_keys.add(key)
                new_rows.append({col: getattr(job, col, "") or "" for col in COLUMNS})

            if not new_rows:
                log.info("No new jobs (skipped {} duplicates)", skipped)
                return 0, skipped

            new_df = pd.DataFrame(new_rows, columns=COLUMNS)

            if self.path.exists():
                existing_df = pd.read_excel(self.path, engine="openpyxl", dtype=str)
                combined = pd.concat([existing_df, new_df], ignore_index=True)
            else:
                combined = new_df

            self._write_styled(combined)
            log.info("Excel: {} saved, {} skipped → {}", len(new_rows), skipped, self.path)
            return len(new_rows), skipped

    def get_stats(self) -> dict:
        if not self.path.exists():
            return {"total_jobs": 0, "file_exists": False}
        df = pd.read_excel(self.path, engine="openpyxl", dtype=str)
        df["fit_score"] = pd.to_numeric(df.get("fit_score", 0), errors="coerce").fillna(0)
        return {
            "file_exists": True,
            "path": str(self.path),
            "total_jobs": len(df),
            "unique_companies": int(df["company_name"].nunique()),
            "avg_fit_score": round(float(df["fit_score"].mean()), 1),
            "high_fit_70plus": int((df["fit_score"] >= 70).sum()),
            "remote_jobs": int(df["remote_status"].str.contains("Remote", case=False, na=False).sum()),
        }

    @staticmethod
    def _row_dedup_key(row: pd.Series) -> str:
        url = str(row.get("job_url", "") or "").strip().lower().rstrip("/")
        if url:
            return url
        name = str(row.get("company_name", "") or "").strip().lower()
        title = str(row.get("job_title", "") or "").strip().lower()
        return f"{name}|{title}" if name and title else ""

    def _write_styled(self, df: pd.DataFrame) -> None:
        for col in COLUMNS:
            if col not in df.columns:
                df[col] = ""
        df = df[COLUMNS]
        df.to_excel(self.path, index=False, engine="openpyxl")

        try:
            wb = load_workbook(self.path)
            ws = wb.active
            ws.title = "Jobs"

            # Style headers
            thin = Side(style="thin", color="CCCCCC")
            for cell in ws[1]:
                cell.font = HEADER_FONT
                cell.fill = HEADER_FILL
                cell.alignment = Alignment(horizontal="center", vertical="center")
                cell.border = Border(bottom=thin)

            # Style data rows
            score_col = COLUMNS.index("fit_score") + 1
            for row_idx in range(2, len(df) + 2):
                is_alt = row_idx % 2 == 0
                for col_idx, col_name in enumerate(COLUMNS, start=1):
                    cell = ws.cell(row=row_idx, column=col_idx)
                    cell.alignment = Alignment(
                        vertical="top", wrap_text=(col_name in WRAP_COLS)
                    )
                    if is_alt:
                        cell.fill = ALT_ROW_FILL

                # Color-code fit score
                score_cell = ws.cell(row=row_idx, column=score_col)
                try:
                    score = int(float(str(score_cell.value or 0)))
                    if score >= 70:
                        score_cell.fill = SCORE_FILLS["high"]
                    elif score >= 40:
                        score_cell.fill = SCORE_FILLS["medium"]
                    else:
                        score_cell.fill = SCORE_FILLS["low"]
                    score_cell.font = Font(bold=True)
                except (ValueError, TypeError):
                    pass

            # Column widths
            for col_idx, col_name in enumerate(COLUMNS, start=1):
                ws.column_dimensions[get_column_letter(col_idx)].width = COL_WIDTHS.get(col_name, 20)

            # Row heights for data rows
            for row_idx in range(2, len(df) + 2):
                ws.row_dimensions[row_idx].height = 80

            ws.freeze_panes = "A2"
            wb.save(self.path)
        except Exception as e:
            log.warning("Styling failed (data still saved): {}", e)


excel_manager = ExcelManager()