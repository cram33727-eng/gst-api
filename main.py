import io
import re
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

def extract_metadata(text):
    """Extracts Invoice No, Date, and GSTIN from raw page text."""
    inv_no, inv_date, gstin = "", "", ""
    
    inv_match = re.search(r'(?:Invoice\s*(?:No|Number|#)|Bill\s*No)[\s.:]+([A-Za-z0-9\/-]+)', text, re.IGNORECASE)
    if inv_match:
        inv_no = inv_match.group(1).strip()

    date_match = re.search(r'(?:Date|Dated)[\s.:]+([0-9]{1,2}[-\/.][0-9]{1,2}[-\/.][0-9]{2,4}|[0-9]{1,2}\s+[A-Za-z]+\s+[0-9]{2,4})', text, re.IGNORECASE)
    if date_match:
        inv_date = date_match.group(1).strip()
        
    gst_match = re.search(r'\b([0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1})\b', text)
    if gst_match:
        gstin = gst_match.group(1).strip()

    return inv_no, inv_date, gstin

def process_pdf(file_bytes, filename):
    extracted_rows = []
    try:
        with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
            for page in pdf.pages:
                text = page.extract_text() or ""
                inv_no, inv_date, gstin = extract_metadata(text)
                
                tables = page.extract_tables()
                for table in tables:
                    if not table or len(table) < 2:
                        continue
                    
                    df = pd.DataFrame(table)
                    header_idx = -1
                    
                    # Locate table headers
                    for i, row in df.iterrows():
                        row_str = " ".join([str(x).lower() for x in row.dropna()]).replace('\n', ' ')
                        if any(k in row_str for k in ['description', 'item', 'product', 'particulars', 'qty', 'quantity', 'rate', 'amount']):
                            header_idx = i
                            break
                    
                    if header_idx == -1:
                        continue
                    
                    headers = [str(col).replace('\n', ' ').strip().lower() for col in df.iloc[header_idx]]
                    data_rows = df.iloc[header_idx + 1:].values
                    
                    # Column index resolution
                    desc_idx = next((i for i, h in enumerate(headers) if any(k in h for k in ['desc', 'item', 'particular', 'product'])), None)
                    hsn_idx = next((i for i, h in enumerate(headers) if 'hsn' in h or 'sac' in h), None)
                    qty_idx = next((i for i, h in enumerate(headers) if 'qty' in h or 'quantity' in h), None)
                    rate_idx = next((i for i, h in enumerate(headers) if 'rate' in h or 'price' in h), None)
                    taxable_idx = next((i for i, h in enumerate(headers) if 'taxable' in h), None)
                    amount_idx = next((i for i, h in enumerate(headers) if 'amount' in h or 'total' in h), None)

                    for row in data_rows:
                        # Skip empty rows or summary/total rows
                        row_text = " ".join([str(x).lower() for x in row if x is not None])
                        if not row_text.strip() or any(term in row_text for term in ['total', 'amount chargeable', 'tax amount', 'round off', 'e. & o.e']):
                            continue
                        
                        desc_val = str(row[desc_idx]).replace('\n', ' ').strip() if desc_idx is not None and row[desc_idx] else ""
                        if not desc_val or desc_val.lower() in ['none', 'nan']:
                            continue
                        
                        hsn_val = str(row[hsn_idx]).replace('\n', ' ').strip() if hsn_idx is not None and row[hsn_idx] else ""
                        qty_val = str(row[qty_idx]).replace('\n', ' ').strip() if qty_idx is not None and row[qty_idx] else ""
                        rate_val = str(row[rate_idx]).replace('\n', ' ').strip() if rate_idx is not None and row[rate_idx] else ""
                        taxable_val = str(row[taxable_idx]).replace('\n', ' ').strip() if taxable_idx is not None and row[taxable_idx] else ""
                        amount_val = str(row[amount_idx]).replace('\n', ' ').strip() if amount_idx is not None and row[amount_idx] else ""

                        extracted_rows.append({
                            "Status": "✅ Verified",
                            "Source_File": filename,
                            "Invoice_No": inv_no,
                            "Invoice_Date": inv_date,
                            "GSTIN": gstin,
                            "Item_Description": desc_val,
                            "HSN_SAC": hsn_val,
                            "Quantity": qty_val,
                            "Rate": rate_val,
                            "Taxable_Value": taxable_val,
                            "Total_Amount": amount_val
                        })
    except Exception as e:
        print(f"Error processing {filename}: {e}")
        
    return pd.DataFrame(extracted_rows)

@app.post("/api/preview")
async def generate_preview(files: List[UploadFile] = File(...)):
    all_dfs = []
    for file in files:
        content = await file.read()
        df = process_pdf(content, file.filename)
        if not df.empty:
            all_dfs.append(df)
        
    if not all_dfs:
        return JSONResponse({"success": False, "message": "No valid line item tables could be extracted."})
        
    master_df = pd.concat(all_dfs, ignore_index=True).fillna("")
    
    return {
        "success": True,
        "total_rows": len(master_df),
        "columns": master_df.columns.tolist(),
        "preview": master_df.head(50).to_dict(orient="records")
    }

@app.post("/api/convert")
async def convert_to_excel(files: List[UploadFile] = File(...)):
    all_dfs = []
    for file in files:
        content = await file.read()
        df = process_pdf(content, file.filename)
        if not df.empty:
            all_dfs.append(df)
        
    if not all_dfs:
        return JSONResponse({"success": False, "message": "No valid tables found."})
        
    master_df = pd.concat(all_dfs, ignore_index=True).fillna("")
    
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        master_df.to_excel(writer, index=False, sheet_name='Standard_GST_Export')
        
    output.seek(0)
    return Response(
        content=output.read(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=Standard_GST_Export.xlsx"}
    )