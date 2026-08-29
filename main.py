import io
import os
import json
import tempfile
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

# Configure Gemini AI 
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)

def extract_with_gemini(file_bytes, filename):
    prompt = """
    You are an expert AI accountant and data extractor for Indian GST Invoices.
    Read the attached document visually and extract all product/item line items into a strict JSON array format.
    Ignore delivery notes, summary totals, or terms and conditions. Only extract the physical items being billed.
    
    If an invoice has multiple items, return multiple objects in the array.
    If a field is missing, use an empty string "". Do not guess values.

    Return ONLY a valid JSON array matching this exact schema:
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
        model = genai.GenerativeModel('gemini-1.5-flash')
        
        # 1. Save the file temporarily to use the official Google File API
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
            tmp.write(file_bytes)
            tmp_path = tmp.name
            
        try:
            # 2. Securely upload the file to Gemini's vision engine
            gemini_file = genai.upload_file(path=tmp_path, display_name=filename)
            
            # 3. Request structured JSON data
            response = model.generate_content(
                [gemini_file, prompt], 
                generation_config={"response_mime_type": "application/json"}
            )
            
            # 4. Clean up the file from Google's servers immediately
            genai.delete_file(gemini_file.name)
            
        finally:
            # Always delete the local temporary file to free up server memory
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        
        # 5. Parse the AI response
        items = json.loads(response.text)
        
        formatted_rows = []
        for item in items:
            formatted_rows.append({
                "Status": "✅ AI Vision Verified",
                "Source_File": filename,
                "Invoice_No": str(item.get("Invoice_No", "")),
                "Invoice_Date": str(item.get("Invoice_Date", "")),
                "GSTIN": str(item.get("GSTIN", "")),
                "Item_Description": str(item.get("Item_Description", "")),
                "HSN_SAC": str(item.get("HSN_SAC", "")),
                "Quantity": str(item.get("Quantity", "")),
                "Rate": str(item.get("Rate", "")),
                "Taxable_Value": str(item.get("Taxable_Value", "")),
                "Total_Amount": str(item.get("Total_Amount", ""))
            })
        return formatted_rows, None
        
    except Exception as e:
        # Pass the exact Python error back so we can see what broke
        print(f"Extraction Error for {filename}: {e}")
        return [], str(e)

@app.post("/api/preview")
async def generate_preview(files: List[UploadFile] = File(...)):
    # Safety Check
    if not GEMINI_API_KEY:
        return JSONResponse({"success": False, "message": "Server Error: GEMINI_API_KEY environment variable is missing on Render."})

    all_rows = []
    errors = []
    
    for file in files:
        content = await file.read()
        rows, err = extract_with_gemini(content, file.filename)
        if rows:
            all_rows.extend(rows)
        if err:
            errors.append(f"{file.filename}: {err}")
        
    if not all_rows:
        # Print the exact error on the red banner
        error_msg = " | ".join(errors) if errors else "AI returned empty data."
        return JSONResponse({"success": False, "message": f"AI Error: {error_msg}"})
        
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
        rows, err = extract_with_gemini(content, file.filename)
        if rows:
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