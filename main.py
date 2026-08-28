from fastapi import FastAPI, File, UploadFile, BackgroundTasks
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from typing import List
import pdfplumber
import pandas as pd
import tempfile
import os
import re

app = FastAPI(title="GST PDF to Excel API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

def cleanup_file(path: str):
    if os.path.exists(path):
        os.remove(path)

def make_columns_unique(columns):
    """Fixes duplicate or empty column names from messy PDFs to prevent crashes."""
    new_cols = []
    counts = {}
    for col in columns:
        c = str(col).strip() if pd.notna(col) else ""
        if c == "None":
            c = ""
        if c not in counts:
            counts[c] = 0
            new_cols.append(c if c else f"Empty_{len(new_cols)+1}")
        else:
            counts[c] += 1
            new_cols.append(f"{c}_{counts[c]}")
    return new_cols

def clean_numeric(val):
    """Extracts raw numbers from messy strings (e.g. 'Rs. 1,200.50' -> 1200.50)"""
    if pd.isna(val) or val == "": 
        return 0.0
    val_str = str(val).replace(',', '').strip()
    try:
        # Find all numbers (including decimals) in the string
        numbers = re.findall(r"[-+]?\d*\.\d+|\d+", val_str)
        return float(numbers[0]) if numbers else 0.0
    except:
        return 0.0

def apply_smart_validation(df):
    """Scans for GST columns and validates that the math adds up."""
    # Try to intelligently find the relevant columns using regex
    taxable_col = next((c for c in df.columns if re.search(r'taxable', str(c), re.IGNORECASE)), None)
    cgst_col = next((c for c in df.columns if re.search(r'cgst', str(c), re.IGNORECASE)), None)
    sgst_col = next((c for c in df.columns if re.search(r'sgst', str(c), re.IGNORECASE)), None)
    igst_col = next((c for c in df.columns if re.search(r'igst', str(c), re.IGNORECASE)), None)
    
    # Find total column (avoiding 'taxable total')
    total_col = next((c for c in df.columns if re.search(r'total', str(c), re.IGNORECASE) and not re.search(r'taxable', str(c), re.IGNORECASE)), None)

    if total_col and taxable_col:
        def check_row(row):
            t = clean_numeric(row.get(taxable_col, 0))
            c = clean_numeric(row.get(cgst_col, 0)) if cgst_col else 0
            s = clean_numeric(row.get(sgst_col, 0)) if sgst_col else 0
            i = clean_numeric(row.get(igst_col, 0)) if igst_col else 0
            tot = clean_numeric(row.get(total_col, 0))
            
            calculated_total = t + c + s + i
            
            # Allow a small margin of error (2 rupees) for rounding differences
            if abs(calculated_total - tot) <= 2.0:
                return "✅ Math Matches"
            elif tot == 0:
                return "⚠️ Skip (No Total)"
            else:
                return f"❌ Mismatch (Calc: {calculated_total:.2f})"
        
        # Insert validation right at the front of the sheet
        df.insert(0, "Smart_Validation", df.apply(check_row, axis=1))
    else:
        df.insert(0, "Smart_Validation", "⚠️ Standard Row (Math check skipped)")
        
    return df

async def process_multiple_files(files: List[UploadFile]):
    """Helper function to process multiple PDFs into a single DataFrame"""
    all_tables = []
    
    for file in files:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
            tmp.write(await file.read())
            tmp_path = tmp.name

        with pdfplumber.open(tmp_path) as pdf:
            for page in pdf.pages:
                extracted = page.extract_tables()
                for t in extracted:
                    if t and len(t) > 1:
                        safe_columns = make_columns_unique(t[0])
                        df = pd.DataFrame(t[1:], columns=safe_columns).dropna(how="all")
                        # Tag every row with the file it came from
                        df.insert(0, "Source_File", file.filename)
                        all_tables.append(df)

        os.remove(tmp_path)
        
    if not all_tables:
        return None
        
    # Combine all files and run math validation
    combined_df = pd.concat(all_tables, ignore_index=True)
    combined_df = apply_smart_validation(combined_df)
    
    return combined_df

@app.post("/api/preview")
async def preview_pdf(files: List[UploadFile] = File(...)):
    combined_df = await process_multiple_files(files)
    
    if combined_df is None:
        return {"success": False, "message": "No tabular data detected in provided PDFs"}
    
    preview_rows = combined_df.head(5).fillna("").to_dict(orient="records")
    
    return {
        "success": True,
        "total_rows": len(combined_df),
        "columns": list(combined_df.columns),
        "preview": preview_rows
    }

@app.post("/api/convert")
async def convert_pdf(background_tasks: BackgroundTasks, files: List[UploadFile] = File(...)):
    combined_df = await process_multiple_files(files)
    
    if combined_df is None:
        return {"success": False, "message": "No tabular data detected in provided PDFs"}

    # Generate the Excel file
    excel_fd, excel_path = tempfile.mkstemp(suffix=".xlsx")
    os.close(excel_fd)
    combined_df.to_excel(excel_path, index=False)
    
    background_tasks.add_task(cleanup_file, excel_path)
    
    # If multiple files, name it 'Batch_Export', otherwise use original name
    export_name = "Batch_Export_extracted.xlsx" if len(files) > 1 else f"{files[0].filename.replace('.pdf', '')}_extracted.xlsx"
    
    return FileResponse(
        path=excel_path, 
        filename=export_name,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

@app.get("/")
def health_check():
    return {"status": "Server running (Multi-file enabled)"}