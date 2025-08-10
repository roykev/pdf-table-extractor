#!/usr/bin/env python3
"""
Simple Kimi VL A3B Thinking Table Extractor
Direct integration with OpenRouter API for table extraction
"""

import os
import json
import base64
import logging
import requests
from typing import List, Dict, Any, Optional
from pathlib import Path

import pandas as pd
from PIL import Image
import fitz  # PyMuPDF

logger = logging.getLogger(__name__)

class SimpleKimiA3BExtractor:
    """Simple table extractor using Kimi VL A3B Thinking via OpenRouter API."""
    
    def __init__(self, api_key: Optional[str] = None):
        """Initialize the Kimi A3B extractor."""
        self.api_key = api_key or os.getenv('OPENROUTER_API_KEY')
        if not self.api_key:
            raise ValueError("API key is required. Set OPENROUTER_API_KEY environment variable or pass api_key parameter.")
        
        self.base_url = "https://openrouter.ai/api/v1"
        self.model = "moonshotai/kimi-vl-a3b-thinking:free"
        self.max_tokens = 2048  # Increased for complex pages
        
    def extract_tables_from_pdf(
        self,
        pdf_path: str,
        pages: Optional[List[int]] = None,
        areas_by_page: Optional[Dict[int, List[List[float]]]] = None,
    ) -> List[Dict[str, Any]]:
        """Extract tables from PDF using Kimi VL A3B Thinking.

        areas_by_page: optional mapping of 1-based page_number -> list of areas
        Each area is [top, left, bottom, right] in PDF points (top-left origin).
        If provided, each area is cropped and processed separately to focus Kimi on that region.
        """
        tables: List[Dict[str, Any]] = []

        try:
            pdf_document = fitz.open(pdf_path)

            if pages is None:
                pages = list(range(len(pdf_document)))

            for page_idx in pages:
                if page_idx >= len(pdf_document):
                    continue

                page_num_1based = page_idx + 1
                logger.info(f"Processing page {page_num_1based} with Kimi A3B")

                # Render full page image at 2x scale
                page = pdf_document[page_idx]
                pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))

                import io
                img_data = pix.tobytes("png")
                base_image = Image.open(io.BytesIO(img_data))

                # Prepare scaling factors: PDF points -> image pixels
                page_w, page_h = page.rect.width, page.rect.height
                img_w, img_h = base_image.size
                scale_x = img_w / page_w if page_w else 1.0
                scale_y = img_h / page_h if page_h else 1.0

                target_areas = []
                if areas_by_page and page_num_1based in areas_by_page:
                    target_areas = areas_by_page[page_num_1based]

                if target_areas:
                    for area in target_areas:
                        try:
                            top, left, bottom, right = area
                            # Convert to pixel crop box
                            px0 = max(0, int(left * scale_x))
                            py0 = max(0, int(top * scale_y))
                            px1 = min(img_w, int(right * scale_x))
                            py1 = min(img_h, int(bottom * scale_y))

                            if px1 - px0 <= 4 or py1 - py0 <= 4:
                                continue

                            crop = base_image.crop((px0, py0, px1, py1))
                            page_tables = self._extract_tables_from_image(crop, page_num_1based)
                            # Attach bbox meta
                            for t in page_tables:
                                t['bbox'] = {'top': top, 'left': left, 'bottom': bottom, 'right': right}
                            tables.extend(page_tables)
                        except Exception as crop_err:
                            logger.debug(f"Crop failed on page {page_num_1based} area {area}: {crop_err}")
                else:
                    # Process entire page
                    page_tables = self._extract_tables_from_image(base_image, page_num_1based)
                    tables.extend(page_tables)

        except Exception as e:
            logger.error(f"Error extracting tables from PDF {pdf_path}: {e}")

        return tables
    
    def _extract_tables_from_image(self, image: Image.Image, page_num: int) -> List[Dict[str, Any]]:
        """Extract tables from a single image using Kimi A3B."""
        tables = []
        
        try:
            # Convert image to base64
            import io
            img_buffer = io.BytesIO()
            image.save(img_buffer, format='PNG')
            img_base64 = base64.b64encode(img_buffer.getvalue()).decode('utf-8')
            
            # Create the prompt for table extraction
            prompt = self._create_table_extraction_prompt()
            
            # Call Kimi A3B via OpenRouter API
            response = self._call_kimi_api(img_base64, prompt)
            
            # Parse the response
            extracted_tables = self._parse_kimi_response(response, page_num)
            tables.extend(extracted_tables)
            
        except Exception as e:
            logger.error(f"Error extracting tables from image on page {page_num}: {e}")
            
        return tables
    
    def _call_kimi_api(self, image_base64: str, prompt: str) -> str:
        """Call Kimi A3B via OpenRouter API."""
        url = f"{self.base_url}/chat/completions"
        
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://github.com/your-repo",  # Optional
            "X-Title": "PDF Table Extractor"  # Optional
        }
        
        data = {
            "model": self.model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": prompt
                        },
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/png;base64,{image_base64}"
                            }
                        }
                    ]
                }
            ],
            "max_tokens": self.max_tokens,
            "temperature": 0.1  # Low temperature for consistent results
        }
        
        try:
            response = requests.post(url, headers=headers, json=data, timeout=60)
            response.raise_for_status()
            
            result = response.json()
            logger.debug(f"API Response structure: {list(result.keys())}")
            
            if 'choices' in result and len(result['choices']) > 0:
                if 'message' in result['choices'][0] and 'content' in result['choices'][0]['message']:
                    return result['choices'][0]['message']['content']
                else:
                    logger.error(f"Unexpected choices structure: {result['choices'][0]}")
                    raise KeyError("message.content not found in choices")
            else:
                logger.error(f"Unexpected API response format. Keys: {list(result.keys())}")
                logger.error(f"Full response: {result}")
                raise KeyError("choices not found in response")
            
        except requests.exceptions.RequestException as e:
            logger.error(f"API request failed: {e}")
            raise
        except KeyError as e:
            logger.error(f"Unexpected API response format: {e}")
            logger.debug(f"Response: {result}")
            raise
    
    def _create_table_extraction_prompt(self) -> str:
        """Create the prompt for Kimi A3B table extraction."""
        return """
Extract all tables from this image. Look for both bordered and borderless tables.

Return ONLY valid JSON in this format:
{
  "tables": [
    {
      "table_id": 1,
      "table_type": "borderless",
      "rows": 1,
      "columns": 17,
      "header": ["COM", "COL", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "L1", "L2", "L3", "L6"],
      "data": [["1.216", "1.233", "1.251", "1.269", "1.282", "1.305", "1.328", "1.349", "1.371", "1.394", "1.415", "1.437", "1.460", "1.479", "1.560", "1.707", "2.094"]],
      "confidence": 0.95
    }
  ]
}

IMPORTANT: Return ONLY the JSON, no other text.
"""
    
    def _parse_kimi_response(self, response: str, page_num: int) -> List[Dict[str, Any]]:
        """Parse Kimi A3B response and convert to table format."""
        tables = []
        
        try:
            # Clean the response - remove any text before the first {
            response = response.strip()
            if not response.startswith('{'):
                json_start = response.find('{')
                if json_start == -1:
                    logger.warning(f"No JSON found in Kimi response on page {page_num}")
                    logger.debug(f"Raw response: {response[:200]}...")
                    return tables
                response = response[json_start:]
            
            # Try to find the complete JSON object
            brace_count = 0
            json_end = -1
            
            for i, char in enumerate(response):
                if char == '{':
                    brace_count += 1
                elif char == '}':
                    brace_count -= 1
                    if brace_count == 0:
                        json_end = i + 1
                        break
            
            if json_end == -1:
                logger.warning(f"Incomplete JSON in Kimi response on page {page_num}")
                logger.warning(f"Raw response (first 500 chars): {response[:500]}...")
                logger.warning(f"Response length: {len(response)} characters")
                # Try to find any partial JSON structure
                if 'tables' in response and '[' in response:
                    logger.warning(f"Found 'tables' keyword in response, attempting partial recovery...")
                    # Try to extract what we can
                    try:
                        # Find the start of tables array
                        tables_start = response.find('"tables"')
                        if tables_start != -1:
                            # Try to find a complete table entry
                            brace_start = response.find('[', tables_start)
                            if brace_start != -1:
                                # Count brackets to find end
                                bracket_count = 0
                                for i in range(brace_start, len(response)):
                                    if response[i] == '[':
                                        bracket_count += 1
                                    elif response[i] == ']':
                                        bracket_count -= 1
                                        if bracket_count == 0:
                                            partial_json = response[:i+1] + '}'
                                            logger.warning(f"Attempting partial JSON recovery: {partial_json[:200]}...")
                                            try:
                                                data = json.loads(partial_json)
                                                logger.warning(f"Partial recovery successful for page {page_num}")
                                                # Process the partial data
                                                for table_data in data.get('tables', []):
                                                    # ... existing table processing code ...
                                                    pass
                                            except json.JSONDecodeError:
                                                logger.warning(f"Partial recovery failed for page {page_num}")
                                                pass
                                            break
                    except Exception as e:
                        logger.warning(f"Error during partial recovery: {e}")
                return tables
            
            json_str = response[:json_end]
            
            # Try to parse the JSON
            try:
                data = json.loads(json_str)
            except json.JSONDecodeError as e:
                logger.warning(f"JSON decode error on page {page_num}: {e}")
                logger.debug(f"Attempted to parse: {json_str[:200]}...")
                return tables
            
            # Process each table
            for table_data in data.get('tables', []):
                try:
                    # Create DataFrame with better error handling
                    if table_data.get('header') and table_data.get('data'):
                        try:
                            df = pd.DataFrame(table_data['data'], columns=table_data['header'])
                        except ValueError as e:
                            # Handle column mismatch - use actual data length
                            data = table_data['data']
                            if data and len(data) > 0:
                                actual_cols = len(data[0]) if data[0] else 0
                                header = table_data['header'][:actual_cols] if len(table_data['header']) > actual_cols else table_data['header']
                                df = pd.DataFrame(data, columns=header)
                            else:
                                df = pd.DataFrame()
                    else:
                        # Fallback for tables without clear header
                        df = pd.DataFrame(table_data.get('data', []))
                    
                    # Create table info
                    table_info = {
                        'page': page_num,
                        'table_index': len(tables) + 1000,  # Offset to avoid conflicts
                        'method': 'kimi_a3b_thinking',
                        'dataframe': df,
                        'raw_data': table_data.get('data', []),
                        'bbox': None,
                        'confidence': table_data.get('confidence', 0.7),
                        'table_type': table_data.get('table_type', 'unknown'),
                        'reasoning': table_data.get('reasoning', '')
                    }
                    
                    tables.append(table_info)
                    logger.info(f"Found table with Kimi A3B on page {page_num} - {len(df)} rows, {len(df.columns)} columns")
                    
                except Exception as e:
                    logger.error(f"Error processing table from Kimi response: {e}")
                    
        except Exception as e:
            logger.error(f"Error parsing Kimi response on page {page_num}: {e}")
            logger.debug(f"Raw response: {response[:200]}...")
            
        return tables

# Integration function for existing PDFTableExtractor
def add_kimi_a3b_to_extractor(pdf_extractor, api_key: Optional[str] = None):
    """Add Kimi A3B extraction method to existing PDFTableExtractor."""
    kimi_extractor = SimpleKimiA3BExtractor(api_key)
    
    def extract_with_kimi_a3b(self, pages: Optional[List[int]] = None) -> List[Dict[str, Any]]:
        """Extract tables using Kimi VL A3B Thinking."""
        logger.info("Extracting tables with Kimi VL A3B Thinking...")
        return kimi_extractor.extract_tables_from_pdf(self.pdf_path, pages)
    
    # Add the method to the PDFTableExtractor class
    pdf_extractor.extract_with_kimi_a3b = extract_with_kimi_a3b.__get__(pdf_extractor)
    
    return pdf_extractor 