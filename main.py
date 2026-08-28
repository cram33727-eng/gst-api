import io
from typing import List
from fastapi import FastAPI, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
import pandas as pd
import pdfplumber

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def process_pdf(file_bytes, filename):
    extracted_data = []
    try:
        with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
            for page in pdf.pages:
                tables = page.extract_tables()
                for table in tables:
                    if not table or len(table) < 2:
                        continue
                    
                    # Convert to DataFrame
                    df = pd.DataFrame(table)
                    
                    # SMART CLEANING: Hunt for the real header row
                    header_idx = 0
                    for i, row in df.iterrows():
                        # Look for common invoice keywords
                        row_str = " ".join([str(x).lower() for x in row.dropna()]).replace('\n', ' ')
                        if any(keyword in row_str for keyword in ['description', 'product', 'qty', 'quantity', 'rate', 'amount', 'hsn']):
                            header_idx = i
                            break
                    
                    # Set the actual header and drop the layout junk above it
                    df.columns = df.iloc[header_idx]
                    df = df.iloc[header_idx + 1:].reset_index(drop=True)
                    
                    # Clean up chaotic column names (remove \n, fill empty names)
                    clean_columns = []
                    for i, col in enumerate(df.columns):
                        clean_name = str(col).replace('\n', ' ').strip()
                        if not clean_name or clean_name.lower() in ['none', 'nan', '']:
                            clean_name = f"Unnamed_Column_{i}"
                        clean_columns.append(clean_name)
                    df.columns = clean_columns

                    # Drop rows & columns that are completely empty
                    df = df.dropna(how='all')
                    df = df.dropna(axis=1, how='all')
                    
                    # Add our smart tracking columns
                    df.insert(0, "Source_File", filename)
                    df.insert(0, "Smart_Validation", "✅ Cleaned & Formatted")

                    extracted_data.append(df)
    except Exception as e:
        print(f"Error processing {filename}: {e}")
        
    return extracted_data

@app.post("/api/preview")
async def generate_preview(files: List[UploadFile] = File(...)):
    all_dfs = []
    for file in files:
        content = await file.read()
        tables = process_pdf(content, file.filename)
        all_dfs.extend(tables)
        
    if not all_dfs:
        return JSONResponse({"success": False, "message": "No standard tables found."})
        
    # Merge all documents together
    master_df = pd.concat(all_dfs, ignore_index=True)
    master_df = master_df.fillna("")
    
    return {
        "success": True,
        "total_rows": len(master_df),
        "columns": master_df.columns.tolist()[:15], # Preview first 15 columns safely
        "preview": master_df.head(50).to_dict(orient="records")
    }

@app.post("/api/convert")
async def convert_to_excel(files: List[UploadFile] = File(...)):
    all_dfs = []
    for file in files:
        content = await file.read()
        tables = process_pdf(content, file.filename)
        all_dfs.extend(tables)
        
    if not all_dfs:
        return JSONResponse({"success": False, "message": "No standard tables found."})
        
    master_df = pd.concat(all_dfs, ignore_index=True)
    master_df = master_df.dropna(axis=1, how='all') # Final sweep of empty columns
    
    output = io.BytesIO()
    # Using default openpyxl or xlsxwriter engine
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        master_df.to_excel(writer, index=False, sheet_name='Extracted_Invoices')
        
    output.seek(0)
    return Response(
        content=output.read(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=extracted.xlsx"}
    )