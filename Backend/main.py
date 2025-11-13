from fastapi import FastAPI, UploadFile, File, Form, HTTPException, status, BackgroundTasks
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
import os
import tempfile
import csv
import zipfile
import asyncio
from pathlib import Path
from typing import Optional, Dict, Any, List, Tuple
import sys
import json
from datetime import datetime
import shutil

# Add the parent directory to Python path to import testing_single_file
sys.path.append(str(Path(__file__).parent.parent))
from testing_single_file import InvoiceAnalyzerTester

app = FastAPI(
    title="Automated Testing",
    description="system for processing Invoices either in bulk formate or as a single Invoice/PDF File ",
    version="1.0.0",
)

# CORS middleware configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configuration
API_BASE_URL = "https://api.m2d.com"
BEARER_TOKEN = "1"

# Health check endpoint
@app.get("/health_check")
async def check_health():
    return {"status": "healthy", "message": "API is running successfully"}

@app.get("/")
async def root():
    return {
        "message": "Automated Testing",
        "endpoints": {
            "health_check": "/health_check",
            "process_pdf": "/process-pdf (POST)",
            "docs": "/docs"
        }
    }
# Process PDF endpoint
@app.post("/process-single-pdf")
async def process_pdf(
    file: UploadFile = File(..., description="PDF file to process"),
    methodology: str = Form("auto", description="Processing methodology: 'activity' or 'spend'")
):
    temp_pdf_path = None
    temp_csv_path = None
    
    try:
        # Validate file type
        if not file.filename.lower().endswith('.pdf'):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only PDF files are allowed"
            )
        
        # Validate methodology
        methodology = methodology.lower()
        if methodology not in ['activity', 'spend']:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Methodology must be either 'activity' or 'spend'"
            )
        
        # Create a temporary file to store the uploaded PDF
        with tempfile.NamedTemporaryFile(delete=False, suffix='.pdf') as temp_pdf:
            try:
                content = await file.read()
                temp_pdf.write(content)
                temp_pdf_path = temp_pdf.name
            except Exception as e:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=f"Error saving uploaded file: {str(e)}"
                )
        
        # Initialize the analyzer
        analyzer = InvoiceAnalyzerTester(API_BASE_URL, BEARER_TOKEN)
        
        # Process the PDF
        result = analyzer.process_invoice(
            file_path=temp_pdf_path,
            methodology=methodology
        )
        
        # Check if processing was successful
        if result.get('status') != 'success':
            error_msg = result.get('error', 'Unknown error during processing')
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"PDF processing failed: {error_msg}"
            )
        
        # Create results directory if it doesn't exist
        results_dir = Path("results")
        results_dir.mkdir(exist_ok=True)
        
        # Generate filename with timestamp
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        csv_filename = f"result_{Path(file.filename).stem}_{timestamp}.csv"
        csv_path = results_dir / csv_filename
        
        # Function to flatten nested dictionaries for CSV
        def flatten_dict(d, parent_key='', sep='_'):
            items = {}
            for k, v in d.items():
                new_key = f"{parent_key}{sep}{k}" if parent_key else k
                if isinstance(v, dict):
                    items.update(flatten_dict(v, new_key, sep=sep))
                elif isinstance(v, list):
                    # Convert lists to JSON strings
                    items[new_key] = json.dumps(v)
                else:
                    items[new_key] = str(v) if v is not None else ""
            return items
        
        # Flatten the result for CSV
        flat_result = flatten_dict(result)
        
        # Write to CSV
        with open(csv_path, 'w', newline='', encoding='utf-8') as f:
            if flat_result:
                writer = csv.DictWriter(f, fieldnames=flat_result.keys())
                writer.writeheader()
                writer.writerow(flat_result)
        
        # Return both JSON response
        return {
            "status": "success",
            "message": "File processed successfully",
            "data": result,
            
        }
        
    except HTTPException as http_exc:
        # Clean up the temporary PDF file if it exists
        if 'temp_pdf_path' in locals() and temp_pdf_path and os.path.exists(temp_pdf_path):
            try:
                os.unlink(temp_pdf_path)
            except Exception as e:
                print(f"Warning: Error cleaning up PDF file: {str(e)}")
        raise http_exc
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"An error occurred: {str(e)}"
        )

async def process_single_pdf_async(file_path: Path, methodology: str, analyzer: InvoiceAnalyzerTester) -> Dict[str, Any]:
    try:
        # Run the synchronous process_invoice in a thread ::::::::::::::::
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            None,
            lambda: analyzer.process_invoice(
                file_path=str(file_path),
                methodology=methodology
            )
        )
        
        if result.get('status') != 'success':
            return {
                "filename": file_path.name,
                "status": "error",
                "error": result.get('error', 'Unknown error during processing')
            }
        
        return {
            "filename": file_path.name,
            "status": "success",
            "data": result
        }
    except Exception as e:
        return {
            "filename": file_path.name,
            "status": "error",
            "error": str(e)
        }

async def process_pdf_batch(pdf_files: List[Path], methodology: str, analyzer: InvoiceAnalyzerTester) -> List[Dict[str, Any]]:
    """Process a batch of PDF files with controlled concurrency."""
    semaphore = asyncio.Semaphore(5)  # Limit to 5 concurrent processes
    
    async def process_with_semaphore(pdf_file: Path) -> Dict[str, Any]:
        async with semaphore:
            return await process_single_pdf_async(pdf_file, methodology, analyzer)
    
    # Process all files concurrently with controlled concurrency
    tasks = [process_with_semaphore(pdf_file) for pdf_file in pdf_files]
    return await asyncio.gather(*tasks, return_exceptions=False)

@app.post("/bulk_processing")
async def bulk_process_pdfs(
    background_tasks: BackgroundTasks,
    zip_file: UploadFile = File(..., description="ZIP file containing PDFs to process"),
    methodology: str = Form("activity", description="Processing methodology: 'activity' or 'spend'")
):
    temp_dir = None
    
    try:
        # Validate input file type
        if not zip_file.filename.lower().endswith('.zip'):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only ZIP files are allowed"
            )
            
        # Validate methodology
        methodology = methodology.lower()
        if methodology not in ['activity', 'spend']:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Methodology must be either 'activity' or 'spend'"
            )
        
        # Create a temporary directory for extraction
        temp_dir = Path(tempfile.mkdtemp())
        zip_path = temp_dir / "uploaded.zip"
        
        # Save the uploaded zip file
        with open(zip_path, 'wb') as f:
            content = await zip_file.read()
            f.write(content)
        
        # Extract the zip file
        extracted_dir = temp_dir / "extracted"
        extracted_dir.mkdir(exist_ok=True)
        
        try:
            with zipfile.ZipFile(zip_path, 'r') as zip_ref:
                zip_ref.extractall(extracted_dir)
        except zipfile.BadZipFile:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid ZIP file"
            )
        
        # Find all PDF files in the extracted directory
        pdf_files = list(extracted_dir.rglob('*.pdf'))
        
        if not pdf_files:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No PDF files found in the ZIP archive"
            )
        
        # Initialize the analyzer
        analyzer = InvoiceAnalyzerTester(API_BASE_URL, BEARER_TOKEN)
        
        # Process all PDF files with controlled concurrency
        results = await process_pdf_batch(pdf_files, methodology, analyzer)
        
        # Count successful and failed processes
        successful = sum(1 for r in results if r.get('status') == 'success')
        failed = len(results) - successful
        
        # Generate a results summary CSV
        results_dir = Path("results")
        results_dir.mkdir(exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        summary_filename = f"bulk_results_{timestamp}.csv"
        summary_path = results_dir / summary_filename
        
        # Write summary CSV
        if results:
            fieldnames = ['filename', 'status', 'error']
            with open(summary_path, 'w', newline='', encoding='utf-8') as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                for result in results:
                    if isinstance(result, dict):  # Ensure it's a result dict
                        writer.writerow({
                            'filename': result.get('filename', 'unknown'),
                            'status': result.get('status', 'error'),
                            'error': result.get('error', '')
                        })
        
        response = {
            "status": "completed",
            "total_files": len(pdf_files),
            "successful": successful,
            "failed": failed,
            "summary_download": f"/download/{summary_filename}",
            "results": results[:10]  # Return first 10 results in response
        }
        
        # Schedule cleanup of temporary directory
        background_tasks.add_task(cleanup_temp_dir, temp_dir)
        
        return response
        
    except HTTPException:
        if temp_dir and temp_dir.exists():
            background_tasks.add_task(cleanup_temp_dir, temp_dir)
        raise
    except Exception as e:
        if temp_dir and temp_dir.exists():
            background_tasks.add_task(cleanup_temp_dir, temp_dir)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"An error occurred during bulk processing: {str(e)}"
        )

def cleanup_temp_dir(temp_dir: Path) -> None:
    """Safely remove temporary directory."""
    try:
        if temp_dir and temp_dir.exists():
            shutil.rmtree(temp_dir, ignore_errors=True)
    except Exception as e:
        print(f"Warning: Error cleaning up temporary directory: {e}")
