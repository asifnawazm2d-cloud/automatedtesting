import requests
import base64
import json
import csv
import os 
import time
import re
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, Any

class InvoiceAnalyzerTester:
    def __init__(self, base_url: str, jwt_token: Optional[str] = None):
        self.base_url = base_url.rstrip('/')
        self.endpoint = f"{self.base_url}/api/v1/invoice-analyzer-v2/invoice"
        self.jwt_token = jwt_token

    def encode_file_to_base64(self, file_path: str) -> str:
        with open(file_path, 'rb') as file:
            encoded = base64.b64encode(file.read()).decode('utf-8')
        return encoded
    
    def process_invoice(
        self, 
        file_path: str, 
        methodology: str,
        timeout: int = 300
    ) -> Dict[Any, Any]:
        
        print(f"\n{'='*60}") 
        print(f"Processing: {file_path}")
        print(f"Methodology: {methodology}")
        print(f"{'='*60}")

        # Validate file exists
        if not Path(file_path).exists():
            raise FileNotFoundError(f"File not found: {file_path}")
        
        # Encode file
        print("Encoding file to base64...")
        document_base64 = self.encode_file_to_base64(file_path)
        
        # Prepare request
        filename = Path(file_path).name
        payload = {
            "document_base64": document_base64,
            "filename": filename
        }
        # Prepare headers
        headers = {
            'Content-Type': 'application/json'
        }
        # Add JWT Bearer token if provided
        if self.jwt_token:
            headers['Authorization'] = f'Bearer {self.jwt_token}'
            print(f"Using JWT Bearer token authentication")
        else:
            print(f"No authentication token (testing without auth)")
        
        # Add methodology
        params = {'methodology': methodology}
        
        # Make request with retry logic
        print(f"Sending request to {self.endpoint}...")
        start_time = time.time()
        
        max_retries = 3
        retry_count = 0
        
        while retry_count < max_retries:
            try:
                response = requests.post(
                    self.endpoint,
                    params=params,
                    headers=headers,
                    json=payload,
                    timeout=timeout
                )
                
                elapsed_time = time.time() - start_time
                print(f"Response received in {elapsed_time:.2f} seconds")
                print(f"Status Code: {response.status_code}")
                
                # Parse response
                try:
                    response_data = response.json()
                except json.JSONDecodeError:
                    response_data = {
                        'status': 'error',
                        'error': f'Invalid JSON response: {response.text[:200]}'
                    }
                # Print response preview if error
                if response.status_code != 200:
                    print(f"Response: {json.dumps(response_data, indent=2)[:500]}")
                
                response_data['_metadata'] = {
                    'file_path': file_path,
                    'status_code': response.status_code,
                    'elapsed_time': elapsed_time,
                    'timestamp': datetime.now().isoformat()
                }

                return response_data
                
            except requests.exceptions.Timeout:
                retry_count += 1
                print(f"WARNING: Request timed out after {timeout} seconds (Attempt {retry_count}/{max_retries})")
                
                if retry_count < max_retries:
                    wait_time = 10 * retry_count
                    print(f"Retrying in {wait_time} seconds...")
                    time.sleep(wait_time)
                else:
                    print(f"ERROR: All {max_retries} attempts failed due to timeout")
                    return {
                        'status': 'error',
                        'error': f'Request timed out after {max_retries} attempts',
                        '_metadata': {
                            'file_path': file_path,
                            'status_code': 408,
                            'elapsed_time': time.time() - start_time,
                            'timestamp': datetime.now().isoformat()
                        }
                    }
            
            except requests.exceptions.RequestException as e:
                retry_count += 1
                print(f"WARNING: Request failed - {str(e)} (Attempt {retry_count}/{max_retries})")
                
                if retry_count < max_retries:
                    wait_time = 10 * retry_count
                    print(f"Retrying in {wait_time} seconds...")
                    time.sleep(wait_time)
                else:
                    print(f"ERROR: All {max_retries} attempts failed")
                    return {
                        'status': 'error',
                        'error': str(e),
                        '_metadata': {
                            'file_path': file_path,
                            'status_code': 0,
                            'elapsed_time': time.time() - start_time,
                            'timestamp': datetime.now().isoformat()
                        }
                    }
        
    def save_single_to_csv(self, response: dict, output_file: str = 'invoice_results.csv'):
        rows = []
        metadata = response.get('_metadata', {})

        # Extract basic info
        base_row = {
            'timestamp': metadata.get('timestamp', ''),
            'file_path': metadata.get('file_path', ''),
            'status_code': metadata.get('status_code', ''),
            'elapsed_time': metadata.get('elapsed_time', ''),
            'api_status': response.get('status', ''),
            'api_message': response.get('message', ''),
        }
        # Check if successful
        if response.get('status') == 'success' and 'result' in response:
            result = response['result']
            formatted = result.get('formatted_result', {})
            emission_calculations = result.get('emission_calculations', [])
            
            # Calculate total emissions from the array
            total_emissions = 0
            if isinstance(emission_calculations, list):
                for item in emission_calculations:
                    try:
                        tco2_value = item.get('tco2', 0)
                        if tco2_value:
                            total_emissions += float(tco2_value)
                    except (ValueError, TypeError):
                        pass

            base_row.update({
                'invoice_name': formatted.get('invoice_name', ''),
                #'invoice_item ':formatted.get('invoice_name',''),

                'supplier': formatted.get('supplier', ''),
                'total_cost': formatted.get('total_cost', ''),
                'methodology': result.get('methodology', ''),
                'total_emissions_tco2': round(total_emissions, 4),
                'extracted_text_length': result.get('extracted_text_length', ''),
            })
            
            if isinstance(emission_calculations, list) and emission_calculations:
                for idx, emission_item in enumerate(emission_calculations, 1):
                    item_row = base_row.copy()
                    
                    factor = emission_item.get('factor', {}) or {}
                    
                    item_row.update({
                        'item_number': idx,
                        'item_name': emission_item.get('name', ''),
                        'item_description': emission_item.get('description', ''),
                        'consumption': emission_item.get('consumption', ''),
                        'consumption_unit': emission_item.get('consumptionUnit', ''),
                        'usages': emission_item.get('usages', ''),
                        'usage_unit': emission_item.get('usageUnit', ''),
                        'scope': emission_item.get('scope', ''),
                        'tag_name': emission_item.get('tagName', ''),
                        'item_tco2': emission_item.get('tco2', ''),
                        'unit_conversion': emission_item.get('unitConversionFromItemToFactor', ''),
                        'weight_confidence': emission_item.get('weightConfidence', ''),
                        
                        # Factor details - safely handle None factor
                        'factor_id': factor.get('id', '') if factor else '',
                        'factor_name': factor.get('name', '') if factor else '',
                        'factor_description': factor.get('description', '') if factor else '',
                        'factor_standard': factor.get('standard_name', '') if factor else '',
                        'factor_co2': factor.get('co2', '') if factor else '',
                        'factor_co2_unit': factor.get('co2_unit', '') if factor else '',
                        'factor_unit_index': factor.get('unit_index', '') if factor else '',
                        'factor_output_unit': factor.get('output_unit', '') if factor else '',
                        'factor_confidence': factor.get('factorConfidence', '') if factor else '',
                        'factor_category': factor.get('category_index', '') if factor else '',
                        'factor_standard_index': factor.get('standard_index', '') if factor else '',
                    })
                
                    rows.append(item_row)
            else:
                # No emission calculations, add base row
                rows.append(base_row)
        else:
            # Error response
            base_row['error'] = response.get('error', response.get('detail', ''))
            rows.append(base_row)
        
        # Write to CSV - append if file exists
        file_exists = Path(output_file).exists()
        
        if rows:
            with open(output_file, 'a', newline='', encoding='utf-8') as f:
                writer = csv.DictWriter(f, fieldnames=rows[0].keys())
                if not file_exists:
                    writer.writeheader()
                writer.writerows(rows)
            
            print(f"Saved {len(rows)} rows to {output_file}")
        else:
            print(" No data to save for this file")
    
    def save_single_to_json(self, response: dict, output_file: str = 'invoice_results.json'):
        """Save single response to JSON - appends to array if file exists"""
        
        responses = []
        
        # Load existing responses if file exists
        if Path(output_file).exists():
            try:
                with open(output_file, 'r', encoding='utf-8') as f:
                    responses = json.load(f)
            except (json.JSONDecodeError, Exception):
                responses = []
        
        # Add new response
        responses.append(response)
        
        # Save all responses
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(responses, f, indent=2, ensure_ascii=False)
        
        print(f"Appended response to {output_file}")


def natural_sort_key(path):
    return [int(text) if text.isdigit() else text.lower() 
            for text in re.split('([0-9]+)', path.name)]

def main():
    # Configuration
    API_BASE_URL = "https://api.m2d.com"
    # bearer  is 1 for 
    JWT_TOKEN = "1" 

    # Folder to process
    folder_path = r'C:\Users\asif.nawaz\testing\Airgas_new_updated_result\Airgas (1)\Airgas'
    print(f"Folder: {folder_path}")
    
    # Get all PDF files from the folder
    folder = Path(folder_path)
    if not folder.exists():
        print(f"ERROR: Folder not found: {folder_path}")
        return
    
    # Find all PDF files in the folder
    pdf_files = list(folder.glob('*.pdf'))
    
    if not pdf_files:
        print(f"No PDF files found in folder: {folder_path}")
        return
    
    pdf_files.sort(key=natural_sort_key)

    print(f"\nFound {len(pdf_files)} PDF files in folder")
    print("\n" + "="*60)
    print("Files will be processed in this order:")
    print("="*60)
    for i, pdf in enumerate(pdf_files, 1):
        print(f"  {i:3d}. {pdf.name}")
    print("="*60 + "\n")
    
    # Confirm before processing
    user_input = input("Press Enter to start processing (or 'q' to quit): ")
    if user_input.lower() == 'q':
        print("Processing cancelled by user")
        return
    
    test_files = [
        {
            'path': str(pdf_file),
            'methodology': 'activity'
        }
        for pdf_file in pdf_files
    ]

    tester = InvoiceAnalyzerTester(API_BASE_URL, JWT_TOKEN)
    # Create output files with timestamp
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    csv_output = os.path.join(folder_path, f'Airgas_updated_results{timestamp}.csv')
    json_output = os.path.join(folder_path, f'Airgas_updated_results{timestamp}.json')
    print(f"\nOutput files:")
    print(f"  CSV:  {csv_output}")
    print(f"  JSON: {json_output}\n")
    
    # Process all files one by one and save after each
    successful_count = 0
    failed_count = 0
 
    for i, test_file in enumerate(test_files, 1):
        print(f"\n{'#'*60}")
        print(f"Processing file {i} of {len(test_files)}")
        print(f"File: {Path(test_file['path']).name}")
        print(f"Methodology: {test_file['methodology']}")
        print(f"{'#'*30}")

        try:
            response = tester.process_invoice(
                file_path=test_file['path'],
                methodology=test_file['methodology'],
                timeout=300
            )

            print(f"\nSaving results for file {i}...")
            tester.save_single_to_csv(response, csv_output)
            tester.save_single_to_json(response, json_output)
            
            if response.get('status') == 'success':
                successful_count += 1
                print(f" SUCCESS: Invoice processed successfully")
            else:
                failed_count += 1
                print(f"✗ FAILED: Invoice processing failed")
            
            #Wait 20 unless its last request
            if i < len(test_files):
                print(f"\nWaiting 20 seconds before next request...")
                time.sleep(20)
            
        except Exception as e:
            failed_count += 1
            print(f"✗ ERROR processing {test_file['path']}: {str(e)}")
            error_response = {
                'status': 'error',
                'error': str(e),
                '_metadata': {
                    'file_path': test_file['path'],
                    'timestamp': datetime.now().isoformat()
                }
            }

            # Save error code :::
            tester.save_single_to_csv(error_response, csv_output)
            tester.save_single_to_json(error_response, json_output)
            
        # Still wait even if there was an error
            if i < len(test_files):
                print(f"\n Waiting 20 seconds before next request...")
                time.sleep(20)
    
    # Final summary
    print(f"\n{'='*60}")
    print("TESTING COMPLETE!")
    print(f"{'='*60}")
    print(f"Total files processed: {len(test_files)}")
    print(f" Successful: {successful_count}")
    print(f"Failed: {failed_count}")
    print(f"Success rate: {(successful_count/len(test_files)*100):.1f}%")
    print(f"{'='*60}")
    print(f"\nResults saved to:")
    print(f"  CSV:  {csv_output}")
    print(f"  JSON: {json_output}")
    print(f"{'='*60}\n")

if __name__ == "__main__":
    main()



