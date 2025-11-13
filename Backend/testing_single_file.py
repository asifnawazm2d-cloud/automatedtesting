import requests
import base64
import json
import csv
import time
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
        methodology: str ,
        timeout: int = 120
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
        
        # Add methodology as query parameter
        params = {'methodology': methodology}
        
        # Make request
        print(f"Sending request to {self.endpoint}...")
        start_time = time.time()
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
            print(f"ERROR: Request timed out after {timeout} seconds")
            return {
                'status': 'error',
                'error': f'Request timed out after {timeout} seconds',
                '_metadata': {
                    'file_path': file_path,
                    'status_code': 408,
                    'elapsed_time': timeout,
                    'timestamp': datetime.now().isoformat()
                }
            }
        except requests.exceptions.RequestException as e:
            print(f"ERROR: Request failed - {str(e)}")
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
            
    def save_single_to_csv(self, response: dict, output_file: str = 'order_document6_results.csv'):
        """Save single response to CSV"""
        
        print(f"\n{'='*60}")
        print(f"Saving results to {output_file}")
        print(f"{'='*60}")
        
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
            
            # Extract invoice-level data
            base_row.update({
                'invoice_name': formatted.get('invoice_name', ''),
                'supplier': formatted.get('supplier', ''),
                'total_cost': formatted.get('total_cost', ''),
                'methodology': result.get('methodology', ''),
                'total_emissions_tco2': round(total_emissions, 4),
                'extracted_text_length': result.get('extracted_text_length', ''),
            })
            
            # Create rows for each emission calculation
            if isinstance(emission_calculations, list) and emission_calculations:
                for idx, emission_item in enumerate(emission_calculations, 1):
                    item_row = base_row.copy()
                    
                    # Get factor details - handle None case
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
        
        # Write to CSV
        if rows:
            fieldnames = rows[0].keys()
            with open(output_file, 'w', newline='', encoding='utf-8') as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(rows)
            
            print(f"✓ Saved {len(rows)} rows to {output_file}")
            print(f"✓ File created: {output_file}")
        else:
            print("No data to save")

    def save_full_json(self, response: dict, output_file: str = 'single_invoice_result.json'):
        """
        Save full API response to JSON file
        """
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(response, f, indent=2, ensure_ascii=False)
        print(f"Saved full response to {output_file}")


def main():
    """Main execution function"""
    
    # Configuration
    API_BASE_URL = "https://api.m2d.com"
    JWT_TOKEN = "1"
    
    # Single file to process
    single_invoice_file = r'C:\Users\asif.nawaz\testing\mc_kasson_4_invoices\McKesson - 76034398 - 030625 - 2674.21.pdf'
    
    # Validate file exists
    if not Path(single_invoice_file).exists():
        print(f"ERROR: File not found: {single_invoice_file}")
        return
    
    print(f"Processing single invoice: {Path(single_invoice_file).name}")
    
    # Initialize tester
    tester = InvoiceAnalyzerTester(API_BASE_URL, JWT_TOKEN)
    
    # Process the single file
    try:
        response = tester.process_invoice(
            file_path=single_invoice_file,
            methodology='activity', 
        )

        # Create timestamp for output files
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        csv_output = f'4th_invoice_result_invoice_results{timestamp}.csv'
        json_output = f'mckasson_new_data_4th_invoice_result_{timestamp}.json'
        
        # Save results
        tester.save_single_to_csv(response, csv_output)
        tester.save_full_json(response, json_output)

        print(f"\n{'='*60}")
        print("PROCESSING COMPLETE!")
        print(f"{'='*60}")
        print(f"Invoice: {Path(single_invoice_file).name}")
        print(f"Status: {response.get('status', 'unknown')}")
        print(f"Results saved to:")
        print(f"  CSV: {csv_output}")
        print(f"  JSON: {json_output}")

    
        if response.get('status') == 'success':
            result = response.get('result', {})
            print(f"\n✓ SUCCESS: Invoice processed successfully")
            print(f"  Methodology: {result.get('methodology', 'N/A')}")
            print(f"  Supplier: {result.get('formatted_result', {}).get('supplier', 'N/A')}")
            print(f"  Total Cost: {result.get('formatted_result', {}).get('total_cost', 'N/A')}")
        else:
            print(f"\n✗ FAILED: {response.get('error', 'Unknown error')}")
            
    except Exception as e:
        print(f"ERROR processing invoice: {str(e)}")


if __name__ == "__main__":
    main()




   