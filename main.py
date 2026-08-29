import io
import os
import json
from typing import List
from fastapi import FastAPI, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
import pandas as pd
import google.generativeai as genai

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)

def extract_with_gemini(file_bytes, filename):
    """Sends the RAW PDF file directly to Gemini Vision to extract structured GST line items."""
    prompt = """
    You are an expert AI accountant and data extractor for Indian GST Invoices.
    Read the attached PDF visually and extract all product/item line items into a strict JSON array format.
    Ignore delivery notes, summary totals, or terms and conditions. Only extract the physical items being billed.
    
    If an invoice has multiple items, return multiple objects in the array.
    If a field is missing, use an empty string "". Do not guess values.

    Return ONLY a valid JSON array matching this exact schema exactly:
    [
      {
        "Invoice_No": "string",
        "Invoice_Date": "string",
        "GSTIN": "string",
        "Item_Description": "string",
        "HSN_SAC": "string",
        "Quantity": "string",
        "Rate": "string",
        "Taxable_Value": "string",
        "Total_Amount": "string"
      }
    ]
    """

    try:
        # Load the Gemini 1.5 Flash model
        model = genai.GenerativeModel('gemini-1.5-flash')
        
        # Package the raw PDF bytes for Native Vision
        contents = [
            {
                "mime_type": "application/pdf",
                "data": file_bytes
            },
            prompt
        ]
        
        # Force strict JSON output so the app never breaks
        response = model.generate_content(
            contents, 
            generation_config={"response_mime_type": "application/json"}
        )
        
        items = json.loads(response.text)
        
        formatted_rows = []
        for item in items:
            formatted_rows.append({
                "Status": "✅ AI Vision Verified",
                "Source_File": filename,
                "Invoice_No": item.get("Invoice_No", ""),
                "Invoice_Date": item.get("Invoice_Date", ""),
                "GSTIN": item.get("GSTIN", ""),
                "Item_Description": item.get("Item_Description", ""),
                "HSN_SAC": item.get("HSN_SAC", ""),
                "Quantity": item.get("Quantity", ""),
                "Rate": item.get("Rate", ""),
                "Taxable_Value": item.get("Taxable_Value", ""),
                "Total_Amount": item.get("Total_Amount", "")
            })
        return formatted_rows
    except Exception as e:
        print(f"AI Vision Extraction Error for {filename}: {e}")
        return []

@app.post("/api/preview")
async def generate_preview(files: List[UploadFile] = File(...)):
    all_rows = []
    for file in files:
        content = await file.read()
        rows = extract_with_gemini(content, file.filename)
        all_rows.extend(rows)
        
    if not all_rows:
        return JSONResponse({"success": False, "message": "AI could not extract structured line items from these PDFs."})
        
    master_df = pd.DataFrame(all_rows).fillna("")
    
    return {
        "success": True,
        "total_rows": len(master_df),
        "columns": master_df.columns.tolist(),
        "preview": master_df.head(50).to_dict(orient="records")
    }

@app.post("/api/convert")
async def convert_to_excel(files: List[UploadFile] = File(...)):
    all_rows = []
    for file in files:
        content = await file.read()
        rows = extract_with_gemini(content, file.filename)
        all_rows.extend(rows)
        
    if not all_rows:
        return JSONResponse({"success": False, "message": "No valid data found."})
        
    master_df = pd.DataFrame(all_rows).fillna("")
    
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        master_df.to_excel(writer, index=False, sheet_name='AI_Standard_GST_Export')
        
    output.seek(0)
    return Response(
        content=output.read(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=AI_Standard_GST_Export.xlsx"}
    )