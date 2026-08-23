from fastapi import FastAPI, File, UploadFile, BackgroundTasks
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
import pdfplumber
import pandas as pd
import tempfile
import os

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

@app.post("/api/preview")
async def preview_pdf(file: UploadFile = File(...)):
    with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
        tmp.write(await file.read())
        tmp_path = tmp.name

    tables_data = []
    with pdfplumber.open(tmp_path) as pdf:
        for page in pdf.pages:
            extracted = page.extract_tables()
            for t in extracted:
                if t and len(t) > 1:
                    safe_columns = make_columns_unique(t[0])
                    df = pd.DataFrame(t[1:], columns=safe_columns).dropna(how="all")
                    tables_data.append(df)

    os.remove(tmp_path)

    if not tables_data:
        return {"success": False, "message": "No tabular data detected in PDF"}

    combined_df = pd.concat(tables_data, ignore_index=True)
    
    preview_rows = combined_df.head(5).fillna("").to_dict(orient="records")
    
    return {
        "success": True,
        "total_rows": len(combined_df),
        "columns": list(combined_df.columns),
        "preview": preview_rows
    }

@app.post("/api/convert")
async def convert_pdf(background_tasks: BackgroundTasks, file: UploadFile = File(...)):
    with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
        tmp.write(await file.read())
        tmp_path = tmp.name

    tables_data = []
    with pdfplumber.open(tmp_path) as pdf:
        for page in pdf.pages:
            extracted = page.extract_tables()
            for t in extracted:
                if t and len(t) > 1:
                    safe_columns = make_columns_unique(t[0])
                    df = pd.DataFrame(t[1:], columns=safe_columns).dropna(how="all")
                    tables_data.append(df)

    os.remove(tmp_path)

    if not tables_data:
        return {"success": False, "message": "No tabular data detected in PDF"}

    combined_df = pd.concat(tables_data, ignore_index=True)

    # Generate the Excel file
    excel_fd, excel_path = tempfile.mkstemp(suffix=".xlsx")
    os.close(excel_fd)
    combined_df.to_excel(excel_path, index=False)
    
    # Safely delete the file from the server after sending it to the user
    background_tasks.add_task(cleanup_file, excel_path)
    
    original_name = file.filename.replace('.pdf', '')
    
    return FileResponse(
        path=excel_path, 
        filename=f"{original_name}_extracted.xlsx",
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

@app.get("/")
def health_check():
    return {"status": "Server running"}
