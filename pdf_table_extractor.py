#!/usr/bin/env python3
"""
PDF Table Extractor with Kimi VL A3B Thinking Integration
Extracts tables from PDF documents using multiple methods including AI-powered extraction
"""

import os
import sys
import logging
import argparse
from typing import List, Dict, Any, Optional
from pathlib import Path

# Add the v_indexer project to the path for Kimi A3B integration
sys.path.append('/home/roy/FS/git/v_indexer')

import pandas as pd
import pdfplumber
import tabula
from reportlab.lib.pagesizes import letter, A4
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, PageBreak
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib import colors
import openpyxl
from openpyxl.styles import Font, Alignment, PatternFill
from docx import Document
from docx.shared import Inches
import re

# Import Kimi A3B extractor
try:
    from kimi_a3b_simple import SimpleKimiA3BExtractor, add_kimi_a3b_to_extractor
    KIMI_A3B_AVAILABLE = True
except ImportError:
    KIMI_A3B_AVAILABLE = False
    print("Warning: Kimi A3B extractor not available. Install required dependencies.")

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Suppress Java logging from tabula-py to avoid JPEG2000 warnings
import warnings
warnings.filterwarnings("ignore", category=UserWarning)
warnings.filterwarnings("ignore", category=DeprecationWarning)

# Suppress ALL Java logging more aggressively
import logging
logging.getLogger('java').setLevel(logging.ERROR)
logging.getLogger('org.apache.pdfbox').setLevel(logging.ERROR)
logging.getLogger('org.apache.pdfbox.contentstream').setLevel(logging.ERROR)
logging.getLogger('org.apache.pdfbox.contentstream.PDFStreamEngine').setLevel(logging.ERROR)

# Also suppress stdout/stderr from Java processes
import os
os.environ['JAVA_TOOL_OPTIONS'] = '-Dorg.apache.commons.logging.Log=org.apache.commons.logging.impl.NoOpLog'

class PDFTableExtractor:
    """Extract tables from PDF documents using multiple methods."""
    
    def __init__(self, pdf_path: str, api_key: Optional[str] = None):
        """Initialize the PDF table extractor."""
        self.pdf_path = pdf_path
        
        # Initialize Kimi A3B if available
        if KIMI_A3B_AVAILABLE and api_key:
            # Add Kimi A3B method to this instance
            add_kimi_a3b_to_extractor(self, api_key)
            self.kimi_a3b_available = True
        else:
            self.kimi_a3b_available = False
    
    def extract_with_pdfplumber(self) -> List[Dict[str, Any]]:
        """Extract tables using pdfplumber library."""
        extracted_tables = []
        
        try:
            logger.info("Extracting tables with pdfplumber...")
            
            with pdfplumber.open(self.pdf_path) as pdf:
                for page_num, page in enumerate(pdf.pages, 1):
                    logger.info(f"Processing page {page_num}")
                    
                    # Try multiple strategies (default and bordered/lines-focused)
                    strategies = [
                        {"name": "default", "settings": {}},
                        {
                            "name": "lines_strict",
                            "settings": {
                                "vertical_strategy": "lines",
                                "horizontal_strategy": "lines",
                                "intersection_tolerance": 5,
                                "snap_tolerance": 3,
                                "join_tolerance": 3,
                                "edge_min_length": 3,
                                "min_words_vertical": 1,
                                "min_words_horizontal": 1,
                                "keep_blank_chars": True,
                                "text_tolerance": 3,
                            },
                        },
                        {
                            "name": "lines_text",
                            "settings": {
                                "vertical_strategy": "lines",
                                "horizontal_strategy": "text",
                                "text_tolerance": 3,
                                "intersection_tolerance": 5,
                                "snap_tolerance": 3,
                                "join_tolerance": 3,
                                "edge_min_length": 3,
                                "keep_blank_chars": True,
                            },
                        },
                        {
                            "name": "text_lines",
                            "settings": {
                                "vertical_strategy": "text",
                                "horizontal_strategy": "lines",
                                "text_tolerance": 3,
                                "intersection_tolerance": 5,
                                "snap_tolerance": 3,
                                "join_tolerance": 3,
                                "edge_min_length": 3,
                                "keep_blank_chars": True,
                            },
                        },
                    ]

                    seen_fingerprints_for_page = set()
                    tables_found_this_page = 0

                    for strat in strategies:
                        try:
                            # Use find_tables for better bordered detection, fallback to extract_tables
                            tables_found = []
                            try:
                                tables_found = page.find_tables(table_settings=strat["settings"]) or []
                                # Convert Table objects to list-of-rows
                                tables_as_rows = []
                                for t in tables_found:
                                    try:
                                        tables_as_rows.append(t.extract())
                                    except Exception:
                                        pass
                            except Exception:
                                tables_as_rows = []

                            if not tables_as_rows:
                                # Fallback direct extraction
                                try:
                                    tables_as_rows = page.extract_tables(table_settings=strat["settings"]) or []
                                except Exception:
                                    tables_as_rows = []

                            for table in tables_as_rows:
                                if not table or len(table) == 0:
                                    continue
                                # Normalize header/data lengths
                                header = table[0]
                                rows = table[1:] if len(table) > 1 else []
                                # Some rows may be shorter; pad to header length
                                max_cols = max(len(header), max((len(r) for r in rows), default=0))
                                header = list(header) + [""] * (max_cols - len(header))
                                normalized_rows = [list(r) + [""] * (max_cols - len(r)) for r in rows]

                                # Create DF
                                df = pd.DataFrame(normalized_rows, columns=header)

                                # Fingerprint to dedupe across strategies
                                fingerprint = str(df.iloc[:2, :3].values.tolist())
                                if fingerprint in seen_fingerprints_for_page:
                                    continue
                                seen_fingerprints_for_page.add(fingerprint)

                                tables_found_this_page += 1
                                table_info = {
                                    'page': page_num,
                                    'table_index': tables_found_this_page,
                                    'method': f"pdfplumber:{strat['name']}",
                                    'dataframe': df,
                                    'raw_data': table,
                                    'bbox': None,
                                    'confidence': 0.9 if 'lines' in strat['name'] else 0.85,
                                }
                                extracted_tables.append(table_info)
                                logger.info(
                                    f"Found table {tables_found_this_page} on page {page_num} with {table_info['method']} - {len(df)} rows, {len(df.columns)} columns"
                                )
                        except Exception as e:
                            logger.debug(f"pdfplumber strategy {strat['name']} failed on page {page_num}: {e}")
                    
                    # Extract borderless tables
                    borderless_tables = self._extract_borderless_tables(page, page_num)
                    extracted_tables.extend(borderless_tables)
                    
        except Exception as e:
            logger.error(f"Error extracting tables with pdfplumber: {e}")
        
        return extracted_tables
    
    def _extract_borderless_tables(self, page, page_num: int) -> List[Dict[str, Any]]:
        """Extract borderless tables by analyzing text patterns and alignment."""
        borderless_tables = []
        
        try:
            # Extract all text with positioning information
            chars = page.chars
            
            if not chars:
                return borderless_tables
            
            # Group characters by y-coordinate (rows) with tolerance
            rows = {}
            for char in chars:
                y = round(char['y0'], 1)  # Round to 0.1 precision for better grouping
                if y not in rows:
                    rows[y] = []
                rows[y].append(char)
            
            # Sort rows by y-coordinate (top to bottom)
            sorted_rows = sorted(rows.items(), key=lambda x: x[0], reverse=True)  # Top to bottom
            
            # Find potential table regions by looking for tabular rows
            # First, collect all tabular rows
            tabular_rows = []
            for y, chars_in_row in sorted_rows:
                # Sort characters in row by x-coordinate (left to right)
                chars_in_row.sort(key=lambda x: x['x0'])
                
                # Extract text from this row
                row_text = ''.join([char['text'] for char in chars_in_row])
                
                # Check if this row looks like part of a table
                if self._is_tabular_row(row_text, chars_in_row):
                    tabular_rows.append((y, row_text))
            
            # Now group tabular rows into table regions based on patterns
            table_regions = []
            current_region = []
            
            logger.info(f"    Starting region grouping with {len(tabular_rows)} tabular rows")
            
            for i, (y, row_text) in enumerate(tabular_rows):
                    # Check if this row should start a new region or continue current one
                    if not current_region:
                        # Start new region
                        current_region.append((y, row_text))
                    else:
                        # Check if this row belongs to the current region
                        last_y, last_text = current_region[-1]
                        
                        # Check if this row is a header row (contains COMCOL or similar patterns)
                        is_current_header = bool(re.search(r'COMCOL|SF\d+|BQ\d+', row_text))
                        is_last_header = bool(re.search(r'COMCOL|SF\d+|BQ\d+', last_text))
                        
                        # Check if this row is a data row (contains concatenated decimal numbers)
                        is_current_data = bool(re.search(r'\d+\.\d+\d+\.\d+', row_text))
                        is_last_data = bool(re.search(r'\d+\.\d+\d+\.\d+', last_text))
                        
                        # Also check for pure decimal number patterns (without dots)
                        if not is_current_data:
                            is_current_data = bool(re.search(r'^\d{3,}', row_text) and len(re.findall(r'\d{3,}', row_text)) >= 10)
                        if not is_last_data:
                            is_last_data = bool(re.search(r'^\d{3,}', last_text) and len(re.findall(r'\d{3,}', last_text)) >= 10)
                        
                        # Special handling for COMCOL patterns - be more aggressive
                        if re.search(r'COMCOL', row_text) or re.search(r'COMCOL', last_text):
                            # If either row contains COMCOL, group them if they're close
                            if abs(y - last_y) < 200:  # More generous spacing for COMCOL
                                current_region.append((y, row_text))
                                continue
                        
                        # If they're close vertically (within 150 points) and have complementary patterns
                        # (header + data, or data + header)
                        if (abs(y - last_y) < 150 and 
                            ((is_current_header and is_last_data) or 
                             (is_current_data and is_last_header))):
                            current_region.append((y, row_text))
                        else:
                            # End current region and start new one
                            if len(current_region) >= 1:
                                table_regions.append(current_region)
                            current_region = [(y, row_text)]
            
            # Handle last region
            if len(current_region) >= 1:
                table_regions.append(current_region)
            
            # Debug: Log the table regions being created
            logger.info(f"    Created {len(table_regions)} table regions:")
            for i, region in enumerate(table_regions):
                logger.info(f"      Region {i+1}: {len(region)} rows")
                for j, (y, text) in enumerate(region):
                    logger.info(f"        Row {j+1} (y={y}): {text[:50]}...")
            

            
            # Now try to merge nearby regions that might be part of the same table
            merged_regions = []
            for region in table_regions:
                if len(region) == 0:
                    continue
                
                # Check if this region has similar structure to any existing merged region
                merged = False
                for merged_region in merged_regions:
                    if self._should_merge_regions(region, merged_region):
                        # Merge the regions
                        merged_region.extend(region)
                        merged = True
                        break
                
                if not merged:
                    merged_regions.append(region)
            
            # Process each merged table region
            for region_idx, region in enumerate(merged_regions):
                if len(region) == 0:
                    continue
                
                # Sort rows by y-coordinate within the region
                region.sort(key=lambda x: x[0], reverse=True)  # Top to bottom
                
                # Extract all rows in this region
                table_rows = [row_text for _, row_text in region]
                
                # Parse the table
                table_data = self._parse_borderless_table(table_rows)
                
                if table_data and len(table_data) >= 1:
                    # Create DataFrame
                    if len(table_data) > 1:
                        df = pd.DataFrame(table_data[1:], columns=table_data[0])
                    else:
                        # Single row table
                        df = pd.DataFrame([table_data[0]], columns=[f'Col_{i+1}' for i in range(len(table_data[0]))])
                    
                    table_info = {
                        'page': page_num,
                        'table_index': len(borderless_tables) + 100 + region_idx,
                        'method': 'pdfplumber_borderless',
                        'dataframe': df,
                        'raw_data': table_data,
                        'bbox': None,
                        'confidence': 0.7
                    }
                    borderless_tables.append(table_info)
                    logger.info(f"Found borderless table on page {page_num} - {len(df)} rows, {len(df.columns)} columns")
                    
        except Exception as e:
            logger.warning(f"Error extracting borderless tables from page {page_num}: {e}")
        
        return borderless_tables
    
    def _is_tabular_row(self, row_text: str, chars_in_row: List[Dict]) -> bool:
        """Check if a row contains tabular data patterns."""
        # Remove extra whitespace
        row_text = row_text.strip()
        
        # Skip very short rows
        if len(row_text) < 5:
            return False
        
        # Skip rows that are clearly not tabular (sentences, paragraphs)
        if len(row_text.split()) > 30:  # Too many words for a table row
            return False
        
        # Pattern 1: Specific header patterns - COMCOL, SF codes, BQ codes
        # Look for specific patterns like "COMCOL1234567891011L1L2L3L6", "SF0294 + SF0292", "BQ1309"
        if re.search(r'COMCOL|SF\d+|BQ\d+', row_text):
            # For COMCOL patterns, just check if it contains COMCOL
            if 'COMCOL' in row_text:
                return True
            # For SF and BQ patterns, count how many specific codes we have
            specific_codes = re.findall(r'SF\d+|BQ\d+', row_text)
            if len(specific_codes) >= 5:  # At least 5 codes to be considered a header
                return True
        
        # Pattern 2: Data row - concatenated decimal numbers (at least 15 numbers)
        # Pattern like: 552560567576581593603612623632644653664673708776957
        if re.match(r'^\d+\.\d+\d+\.\d+', row_text):
            decimal_numbers = re.findall(r'\d+\.\d{3}', row_text)
            if len(decimal_numbers) >= 15:  # At least 15 decimal numbers
                return True
        
        # Pattern 3: Header row - space-separated alphanumeric codes
        # Look for pattern: letters/numbers separated by spaces, with at least 10 items
        if re.search(r'\b[A-Za-z0-9]+\s+[A-Za-z0-9]+\s+[A-Za-z0-9]+\s+[A-Za-z0-9]+\s+[A-Za-z0-9]+\s+[A-Za-z0-9]+\s+[A-Za-z0-9]+\s+[A-Za-z0-9]+\s+[A-Za-z0-9]+\s+[A-Za-z0-9]+', row_text):
            # Count the number of space-separated items
            items = row_text.split()
            if len(items) >= 10:  # At least 10 items to be considered a header row
                return True
        
        # Pattern 4: Data row - repeated decimal numbers (at least 10)
        if re.search(r'\d+\.\d{3}', row_text) and len(re.findall(r'\d+\.\d{3}', row_text)) >= 10:
            return True
        
        # Pattern 5: Alphanumeric codes with consistent spacing (at least 10 codes)
        if re.search(r'[A-Z]{2,}\d+', row_text) and len(re.findall(r'[A-Z]{2,}\d+', row_text)) >= 10:
            return True
        
        # Pattern 6: Consistent character spacing (indicating columns) - only if we have many characters
        if len(chars_in_row) > 20:  # Need many characters for spacing analysis
            x_positions = [char['x0'] for char in chars_in_row]
            x_diffs = [x_positions[i+1] - x_positions[i] for i in range(len(x_positions)-1)]
            
            if len(x_diffs) > 10:  # Need many spacing measurements
                # Calculate average spacing and check for consistency
                avg_spacing = sum(x_diffs) / len(x_diffs)
                consistent_spacing = sum(1 for diff in x_diffs if abs(diff - avg_spacing) < avg_spacing * 0.3)
                
                if consistent_spacing > len(x_diffs) * 0.8:  # 80% of spacings are consistent
                    return True
        
        return False
    
    def _parse_borderless_table(self, table_rows: List[str]) -> List[List[str]]:
        """Parse borderless table rows into structured data."""
        if not table_rows:
            return []
        
        # Try to identify column boundaries based on spacing
        parsed_table = []
        
        for row in table_rows:
            # Split by common delimiters or spacing patterns
            columns = self._split_row_into_columns(row)
            if columns:
                parsed_table.append(columns)
        
        # Ensure all rows have the same number of columns
        if parsed_table:
            max_cols = max(len(row) for row in parsed_table)
            normalized_table = []
            
            for row in parsed_table:
                # Pad shorter rows with empty strings
                while len(row) < max_cols:
                    row.append('')
                normalized_table.append(row)
            
            return normalized_table
        
        return parsed_table
    
    def _split_row_into_columns(self, row_text: str) -> List[str]:
        """Split a row text into columns based on spacing and patterns."""
        # Remove extra whitespace
        row_text = row_text.strip()
        
        # Strategy 1: Handle specific header patterns - COMCOL, SF codes, BQ codes
        # Pattern: "COMCOL1234567891011L1L2L3L6" or "SF0294 + SF0292 + SF0295"
        if re.search(r'COMCOL|SF\d+|BQ\d+', row_text):
            # For COMCOL patterns, split into individual characters/numbers
            if 'COMCOL' in row_text:
                # Split COMCOL pattern into individual columns
                # Pattern: COMCOL1234567891011L1L2L3L6
                # Split into: COMCOL, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, L1, L2, L3, L6
                comcol_match = re.search(r'COMCOL(\d+)(\d+)(\d+)(\d+)(\d+)(\d+)(\d+)(\d+)(\d+)(\d+)(\d+)(\d+)(L\d+)(L\d+)(L\d+)(L\d+)', row_text)
                if comcol_match:
                    return ['COMCOL'] + list(comcol_match.groups())
                else:
                    # Fallback: split by character boundaries
                    parts = re.split(r'(?<=[A-Z])(?=\d)|(?<=\d)(?=[A-Z])', row_text)
                    if len(parts) >= 10:
                        return parts
            
            # For SF and BQ patterns, extract all specific codes
            specific_codes = re.findall(r'SF\d+|BQ\d+', row_text)
            if len(specific_codes) >= 5:  # At least 5 codes
                return specific_codes
        
        # Strategy 2: Handle header row format (space-separated alphanumeric codes)
        # Pattern: Any sequence of space-separated alphanumeric codes
        # Look for pattern: letters/numbers separated by spaces, with at least 10 items
        if re.search(r'\b[A-Za-z0-9]+\s+[A-Za-z0-9]+\s+[A-Za-z0-9]+\s+[A-Za-z0-9]+\s+[A-Za-z0-9]+\s+[A-Za-z0-9]+\s+[A-Za-z0-9]+\s+[A-Za-z0-9]+\s+[A-Za-z0-9]+\s+[A-Za-z0-9]+', row_text):
            # Split by spaces for header row
            columns = [col.strip() for col in row_text.split() if col.strip()]
            if len(columns) >= 10:  # Should have at least 10 columns for this pattern
                return columns
        
        # Strategy 3: Handle data row format (concatenated decimal numbers without delimiters)
        # Pattern: 552560567576581593603612623632644653664673708776957
        if re.match(r'^\d+\.\d+\d+\.\d+', row_text):
            # Extract all decimal numbers - handle variable decimal places
            # Look for numbers like 1.216, 1.233, 1.2, etc.
            decimal_numbers = re.findall(r'\d+\.\d+', row_text)
            if len(decimal_numbers) >= 15:  # Should have at least 15 decimal numbers
                return decimal_numbers
        
        # Strategy 3: Split decimal numbers with more precise pattern
        # Look for pattern: digit.digit (e.g., 1.146, 1.164, etc.)
        decimal_pattern = r'\d+\.\d{3,4}'  # More specific for 3-4 decimal places
        decimal_numbers = re.findall(decimal_pattern, row_text)
        if len(decimal_numbers) >= 10:  # At least 10 decimal numbers to be considered a table
            return decimal_numbers
        
        # Strategy 4: Split alphanumeric codes more precisely
        # Look for patterns like: COMCOL1234567891011L1L2L3L6
        # Split by: letters followed by numbers, or single letters
        alphanumeric_pattern = r'[A-Z]+\d*|[A-Z]\d+'
        alphanumeric_codes = re.findall(alphanumeric_pattern, row_text)
        if len(alphanumeric_codes) >= 10:  # At least 10 codes to be considered a table
            return alphanumeric_codes
        
        # Strategy 5: Split by character boundaries for decimal numbers
        # This handles cases where numbers are concatenated without spaces
        if re.search(r'\d+\.\d+\d+\.\d+', row_text):
            # Split by finding the boundary between decimal numbers
            # Look for pattern: digit.digit followed immediately by digit.digit
            parts = re.split(r'(?<=\d)(?=\d+\.)', row_text)
            if len(parts) > 1:
                # Clean up the parts
                cleaned_parts = []
                for part in parts:
                    part = part.strip()
                    if part:
                        # Extract just the decimal number from each part
                        decimal_match = re.search(r'\d+\.\d+', part)
                        if decimal_match:
                            cleaned_parts.append(decimal_match.group())
                        else:
                            cleaned_parts.append(part)
                if len(cleaned_parts) >= 10:
                    return cleaned_parts
        
        # Strategy 6: Split by multiple spaces
        if '  ' in row_text:
            columns = [col.strip() for col in row_text.split('  ') if col.strip()]
            if len(columns) > 1:
                return columns
        
        # Strategy 7: Split by single spaces but group related items
        words = row_text.split()
        if len(words) > 3:
            # Group words that look like they belong together
            columns = []
            current_col = []
            
            for word in words:
                # If word looks like a number or code, it might be a new column
                if re.match(r'^\d+\.\d+$', word) or re.match(r'^[A-Z]{2,}\d+$', word):
                    if current_col:
                        columns.append(' '.join(current_col))
                        current_col = []
                current_col.append(word)
            
            if current_col:
                columns.append(' '.join(current_col))
            
            if len(columns) > 1:
                return columns
        
        # Strategy 8: Return as single column if no clear pattern
        return [row_text]
    
    def _should_merge_regions(self, region1, region2):
        """Check if two regions should be merged based on proximity and structure."""
        if not region1 or not region2:
            return False
        
        # Check vertical proximity (y-coordinates)
        y1_min = min(y for y, _ in region1)
        y1_max = max(y for y, _ in region1)
        y2_min = min(y for y, _ in region2)
        y2_max = max(y for y, _ in region2)
        
        # If regions are close vertically (within 50 points)
        if abs(y1_min - y2_max) < 50 or abs(y2_min - y1_max) < 50:
            # Check if they have similar column structures
            row1_text = region1[0][1]  # First row of region1
            row2_text = region2[0][1]  # First row of region2
            
            # Parse both rows to see if they have similar column counts
            cols1 = self._split_row_into_columns(row1_text)
            cols2 = self._split_row_into_columns(row2_text)
            
            # If both rows have similar number of columns (within 2)
            if abs(len(cols1) - len(cols2)) <= 2:
                return True
        
        return False
    
    def extract_with_tabula(self) -> List[Dict[str, Any]]:
        """Extract tables using tabula-py library."""
        extracted_tables = []
        
        try:
            logger.info("Extracting tables with tabula-py...")
            
            # Suppress Java logging to avoid JPEG2000 warnings
            import logging
            import warnings
            
            # Suppress Java logging
            java_logger = logging.getLogger('java')
            java_logger.setLevel(logging.ERROR)
            
            # Suppress warnings
            warnings.filterwarnings("ignore", category=UserWarning)
            
            # Process page by page for better control
            with pdfplumber.open(self.pdf_path) as pdf:
                for page_num, page in enumerate(pdf.pages, 1):
                    logger.info(f"Processing page {page_num} with tabula")
                    
                    try:
                        # Collect candidate table areas using pdfplumber line-detection to guide Tabula
                        candidate_areas = []  # Each area: [top, left, bottom, right] in Tabula coords
                        try:
                            page_height = page.height
                            # Use strong line strategies to find bordered tables
                            line_strategies = [
                                {
                                    "vertical_strategy": "lines",
                                    "horizontal_strategy": "lines",
                                    "intersection_tolerance": 5,
                                    "snap_tolerance": 3,
                                    "join_tolerance": 3,
                                    "edge_min_length": 3,
                                },
                                {
                                    "vertical_strategy": "lines",
                                    "horizontal_strategy": "text",
                                    "intersection_tolerance": 5,
                                },
                                {
                                    "vertical_strategy": "text",
                                    "horizontal_strategy": "lines",
                                    "intersection_tolerance": 5,
                                },
                            ]
                            seen_bbox = set()
                            for ls in line_strategies:
                                try:
                                    t_objs = page.find_tables(table_settings=ls) or []
                                except Exception:
                                    t_objs = []
                                for t in t_objs:
                                    try:
                                        x0, y0, x1, y1 = t.bbox
                                        # Normalize and slightly expand bbox to ensure coverage
                                        pad = 2
                                        x0 = max(0, x0 - pad)
                                        y0 = max(0, y0 - pad)
                                        x1 = min(page.width, x1 + pad)
                                        y1 = min(page.height, y1 + pad)
                                        # Deduplicate by rounded bbox
                                        key = (round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1))
                                        if key in seen_bbox:
                                            continue
                                        seen_bbox.add(key)
                                        # Convert to Tabula area coords (top-left origin)
                                        top = page_height - y1
                                        left = x0
                                        bottom = page_height - y0
                                        right = x1
                                        candidate_areas.append([top, left, bottom, right])
                                    except Exception:
                                        continue
                        except Exception:
                            pass

                        # Try multiple strategies for bordered vs stream-like tables
                        strategies = [
                            {"name": "lattice_strict", "lattice": True,  "stream": False, "guess": False},
                            {"name": "lattice_guess",  "lattice": True,  "stream": False, "guess": True},
                            {"name": "stream_guess",   "lattice": False, "stream": True,  "guess": True},
                            {"name": "stream_strict",  "lattice": False, "stream": True,  "guess": False},
                        ]

                        # Fingerprints to dedupe per-page across strategies
                        seen_fingerprints_for_page = set()
                        tables_found_this_page = 0

                        for strat in strategies:
                            try:
                                logger.debug(
                                    f"Tabula strategy {strat['name']} on page {page_num} (lattice={strat['lattice']}, stream={strat['stream']}, guess={strat['guess']})"
                                )

                                def _consume_tables(area=None):
                                    return tabula.read_pdf(
                                        self.pdf_path,
                                        pages=page_num,
                                        guess=strat["guess"],
                                        lattice=strat["lattice"],
                                        stream=strat["stream"],
                                        multiple_tables=True,
                                        area=area,
                                        pandas_options={'header': None}
                                    ) or []

                                # First, if we have candidate areas, try them
                                tables = []
                                if candidate_areas:
                                    for area in candidate_areas:
                                        try:
                                            tables.extend(_consume_tables(area=area))
                                        except Exception:
                                            continue
                                else:
                                    # No areas detected: run full-page
                                    tables = _consume_tables(area=None)

                                for table in tables:
                                    if table is None or table.empty:
                                        continue

                                    # Clean the table
                                    table = table.dropna(how='all').dropna(axis=1, how='all')
                                    if len(table) == 0 or len(table.columns) == 0:
                                        continue

                                    # Create a small content fingerprint to dedupe
                                    try:
                                        fingerprint = str(table.iloc[:3, :5].values.tolist())
                                    except Exception:
                                        fingerprint = str(table.values.tolist())[:256]

                                    if fingerprint in seen_fingerprints_for_page:
                                        continue
                                    seen_fingerprints_for_page.add(fingerprint)

                                    tables_found_this_page += 1
                                    table_info = {
                                        'page': page_num,
                                        'table_index': tables_found_this_page,
                                        'method': f"tabula:{strat['name']}",
                                        'dataframe': table,
                                        'raw_data': table.values.tolist(),
                                        'bbox': None,
                                        'confidence': 0.85 if strat['lattice'] else 0.75
                                    }
                                    extracted_tables.append(table_info)
                                    logger.info(
                                        f"Found table {tables_found_this_page} on page {page_num} with {table_info['method']} - {len(table)} rows, {len(table.columns)} columns"
                                    )

                            except Exception as strat_err:
                                logger.debug(f"Tabula strategy {strat['name']} failed on page {page_num}: {strat_err}")

                    except Exception as e:
                        logger.warning(f"Error processing page {page_num} with tabula: {e}")
                        continue
                        
        except Exception as e:
            logger.error(f"Error extracting tables with tabula: {e}")
        
        return extracted_tables
    
    def extract_with_kimi_a3b(self, pages: Optional[List[int]] = None) -> List[Dict[str, Any]]:
        """Extract tables using Kimi VL A3B Thinking."""
        if not self.kimi_a3b_available:
            logger.warning("Kimi A3B extractor not available. Please provide API key.")
            return []
        
        logger.info("Extracting tables with Kimi VL A3B Thinking...")
        return self.kimi_a3b_extractor.extract_tables_from_pdf(self.pdf_path, pages)
    
    def extract_all_tables(self, methods: Optional[List[str]] = None, api_key: Optional[str] = None) -> List[Dict[str, Any]]:
        """Extract tables using multiple methods and deduplicate results."""
        if methods is None:
            methods = ['pdfplumber', 'tabula']
            if KIMI_A3B_AVAILABLE and api_key:
                methods.append('kimi_a3b')
        
        all_tables = []
        
        # Extract tables using each method
        for method in methods:
            try:
                if method == 'pdfplumber':
                    tables = self.extract_with_pdfplumber()
                elif method == 'tabula':
                    tables = self.extract_with_tabula()
                elif method == 'kimi_a3b':
                    tables = self.extract_with_kimi_a3b()
                else:
                    logger.warning(f"Unknown method: {method}")
                    continue
                
                all_tables.extend(tables)
                logger.info(f"Extracted {len(tables)} tables using {method}")
                
            except Exception as e:
                logger.error(f"Error extracting tables with {method}: {e}")
        
        # Deduplicate tables based on content fingerprint
        deduplicated_tables = self._deduplicate_tables(all_tables)
        
        logger.info(f"Extraction Summary:")
        logger.info(f"Total tables found: {len(deduplicated_tables)}")
        
        return deduplicated_tables
    
    def _deduplicate_tables(self, tables: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Remove duplicate tables based on content similarity."""
        unique_tables = []
        seen_fingerprints = set()
        
        for table in tables:
            # Create a fingerprint based on table content
            df = table['dataframe']
            if len(df) > 0:
                # Use first few cells as fingerprint
                fingerprint = str(df.iloc[:2, :3].values.tolist())
            else:
                fingerprint = str(table['raw_data'])
            
            if fingerprint not in seen_fingerprints:
                seen_fingerprints.add(fingerprint)
                unique_tables.append(table)
            else:
                logger.debug(f"Deduplicated table on page {table['page']}")
        
        logger.info(f"Deduplication: {len(tables)} -> {len(unique_tables)} tables")
        return unique_tables
    
    def get_table_summary(self) -> Dict[str, Any]:
        """Get summary statistics of extracted tables."""
        if not self.tables:
            return {}
            
        summary = {
            'total_tables': len(self.tables),
            'pages_with_tables': len(set(table['page'] for table in self.tables)),
            'methods_used': list(set(table['method'] for table in self.tables)),
            'tables_per_page': {},
            'total_rows': 0,
            'total_columns': 0
        }
        
        for table in self.tables:
            page = table['page']
            summary['tables_per_page'][page] = summary['tables_per_page'].get(page, 0) + 1
            
            df = table['dataframe']
            summary['total_rows'] += len(df)
            summary['total_columns'] += len(df.columns)
        
        return summary


class TableDocumentGenerator:
    """Generate multi-page documents from extracted tables."""
    
    def __init__(self, tables: List[Dict[str, Any]], metadata: Dict[str, Any]):
        self.tables = tables
        self.metadata = metadata
        
    def generate_pdf_report(self, output_path: str) -> str:
        """Generate a PDF report with all extracted tables."""
        logger.info(f"Generating PDF report: {output_path}")
        
        doc = SimpleDocTemplate(output_path, pagesize=A4)
        story = []
        styles = getSampleStyleSheet()
        
        # Title page
        title_style = ParagraphStyle(
            'CustomTitle',
            parent=styles['Heading1'],
            fontSize=24,
            spaceAfter=30,
            alignment=1  # Center alignment
        )
        
        story.append(Paragraph("PDF Table Extraction Report", title_style))
        story.append(Spacer(1, 20))
        
        # Metadata
        meta_style = styles['Normal']
        story.append(Paragraph(f"<b>Document Title:</b> {self.metadata.get('title', 'Unknown')}", meta_style))
        story.append(Paragraph(f"<b>Author:</b> {self.metadata.get('author', 'Unknown')}", meta_style))
        story.append(Paragraph(f"<b>Subject:</b> {self.metadata.get('subject', 'Unknown')}", meta_style))
        story.append(Paragraph(f"<b>Total Pages:</b> {self.metadata.get('pages', 0)}", meta_style))
        story.append(Paragraph(f"<b>Total Tables Extracted:</b> {len(self.tables)}", meta_style))
        story.append(PageBreak())
        
        # Table of contents
        story.append(Paragraph("Table of Contents", styles['Heading2']))
        story.append(Spacer(1, 12))
        
        for i, table in enumerate(self.tables, 1):
            toc_entry = f"Table {i}: Page {table['page']} (Method: {table['method']})"
            story.append(Paragraph(toc_entry, styles['Normal']))
        
        story.append(PageBreak())
        
        # Individual tables
        for i, table in enumerate(self.tables, 1):
            # Table header
            header_text = f"Table {i} - Page {table['page']} (Extracted using {table['method']})"
            story.append(Paragraph(header_text, styles['Heading2']))
            story.append(Spacer(1, 12))
            
            # Convert DataFrame to table format
            df = table['dataframe']
            table_data = [df.columns.tolist()] + df.values.tolist()
            
            # Create ReportLab table
            rl_table = Table(table_data)
            
            # Style the table
            table_style = TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, 0), 12),
                ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
                ('GRID', (0, 0), (-1, -1), 1, colors.black),
                ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
                ('FONTSIZE', (0, 1), (-1, -1), 10),
                ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ])
            rl_table.setStyle(table_style)
            
            story.append(rl_table)
            story.append(Spacer(1, 20))
            
            # Add page break if not the last table
            if i < len(self.tables):
                story.append(PageBreak())
        
        # Build the PDF
        doc.build(story)
        logger.info(f"PDF report generated successfully: {output_path}")
        return output_path
    
    def generate_excel_report(self, output_path: str) -> str:
        """Generate an Excel file with all tables in separate sheets."""
        logger.info(f"Generating Excel report: {output_path}")
        
        with pd.ExcelWriter(output_path, engine='openpyxl') as writer:
            # Summary sheet
            summary_data = {
                'Metric': ['Total Tables', 'Pages with Tables', 'Total Rows', 'Total Columns'],
                'Value': [
                    len(self.tables),
                    len(set(table['page'] for table in self.tables)),
                    sum(len(table['dataframe']) for table in self.tables),
                    sum(len(table['dataframe'].columns) for table in self.tables)
                ]
            }
            summary_df = pd.DataFrame(summary_data)
            summary_df.to_excel(writer, sheet_name='Summary', index=False)
            
            # Individual table sheets
            for i, table in enumerate(self.tables, 1):
                sheet_name = f"Table_{i}_Page_{table['page']}"
                # Excel sheet names have a 31 character limit
                if len(sheet_name) > 31:
                    sheet_name = f"Table_{i}_P{table['page']}"
                
                table['dataframe'].to_excel(writer, sheet_name=sheet_name, index=False)
        
        logger.info(f"Excel report generated successfully: {output_path}")
        return output_path
    
    def generate_word_report(self, output_path: str) -> str:
        """Generate a Word document with all extracted tables."""
        logger.info(f"Generating Word report: {output_path}")
        
        doc = Document()
        
        # Title
        doc.add_heading('PDF Table Extraction Report', 0)
        doc.add_paragraph()
        
        # Metadata
        doc.add_heading('Document Information', level=1)
        doc.add_paragraph(f'Document Title: {self.metadata.get("title", "Unknown")}')
        doc.add_paragraph(f'Author: {self.metadata.get("author", "Unknown")}')
        doc.add_paragraph(f'Subject: {self.metadata.get("subject", "Unknown")}')
        doc.add_paragraph(f'Total Pages: {self.metadata.get("pages", 0)}')
        doc.add_paragraph(f'Total Tables Extracted: {len(self.tables)}')
        doc.add_paragraph()
        
        # Individual tables
        for i, table in enumerate(self.tables, 1):
            # Table header
            doc.add_heading(f'Table {i} - Page {table["page"]} ({table["method"]})', level=2)
            
            # Add table to document
            df = table['dataframe']
            table_data = [df.columns.tolist()] + df.values.tolist()
            
            # Create Word table
            word_table = doc.add_table(rows=len(table_data), cols=len(table_data[0]))
            word_table.style = 'Table Grid'
            
            # Populate table
            for row_idx, row_data in enumerate(table_data):
                for col_idx, cell_data in enumerate(row_data):
                    cell = word_table.cell(row_idx, col_idx)
                    cell.text = str(cell_data) if cell_data is not None else ''
            
            doc.add_paragraph()
        
        doc.save(output_path)
        logger.info(f"Word report generated successfully: {output_path}")
        return output_path


def main():
    """Main function to run the PDF table extraction."""
    parser = argparse.ArgumentParser(description='Extract tables from PDF and generate reports')
    parser.add_argument('pdf_path', help='Path to the input PDF file')
    parser.add_argument('--output-dir', default='output', help='Output directory for reports')
    parser.add_argument('--formats', nargs='+', default=['pdf', 'excel', 'word'], 
                       choices=['pdf', 'excel', 'word'], help='Output formats')
    parser.add_argument('--method', choices=['pdfplumber', 'tabula', 'both'], default='both',
                       help='Extraction method to use')
    parser.add_argument('--api-key', help='API key for Kimi VL A3B Thinking (required for kimi_a3b method)')
    
    args = parser.parse_args()
    
    # Validate input file
    if not os.path.exists(args.pdf_path):
        logger.error(f"PDF file not found: {args.pdf_path}")
        sys.exit(1)
    
    # Create output directory
    output_dir = Path(args.output_dir)
    output_dir.mkdir(exist_ok=True)
    
    # Extract tables
    extractor = PDFTableExtractor(args.pdf_path, args.api_key)
    
    if args.method == 'pdfplumber':
        tables = extractor.extract_with_pdfplumber()
    elif args.method == 'tabula':
        tables = extractor.extract_with_tabula()
    elif args.method == 'kimi_a3b':
        if not args.api_key:
            logger.error("API key is required for the 'kimi_a3b' method.")
            sys.exit(1)
        tables = extractor.extract_with_kimi_a3b()
    else:
        tables = extractor.extract_all_tables()
    
    if not tables:
        logger.warning("No tables found in the PDF")
        return
    
    # Print summary
    summary = extractor.get_table_summary()
    logger.info("Extraction Summary:")
    for key, value in summary.items():
        logger.info(f"  {key}: {value}")
    
    # Generate reports
    generator = TableDocumentGenerator(tables, extractor.metadata)
    base_name = Path(args.pdf_path).stem
    
    for format_type in args.formats:
        if format_type == 'pdf':
            output_path = output_dir / f"{base_name}_tables.pdf"
            generator.generate_pdf_report(str(output_path))
        elif format_type == 'excel':
            output_path = output_dir / f"{base_name}_tables.xlsx"
            generator.generate_excel_report(str(output_path))
        elif format_type == 'word':
            output_path = output_dir / f"{base_name}_tables.docx"
            generator.generate_word_report(str(output_path))
    
    logger.info(f"All reports generated in: {output_dir}")


if __name__ == "__main__":
    main() 