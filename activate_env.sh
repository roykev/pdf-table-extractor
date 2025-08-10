#!/bin/bash
# PDF Table Extractor - Environment Activation Script

echo "🚀 Activating PDF Table Extractor Environment"
echo "=============================================="

# Check if virtual environment exists
if [ ! -d "pdf_extractor_env" ]; then
    echo "❌ Virtual environment not found. Creating it..."
    python -m venv pdf_extractor_env
fi

# Activate virtual environment
echo "📦 Activating virtual environment..."
source pdf_extractor_env/bin/activate

# Check if requirements are installed
echo "🔍 Checking dependencies..."
if ! python -c "import pdfplumber, tabula, pandas, reportlab" 2>/dev/null; then
    echo "📥 Installing dependencies..."
    pip install -r requirements.txt
    pip install jpype1
else
    echo "✅ Dependencies already installed"
fi

# Test the installation
echo "🧪 Testing installation..."
python test_extraction.py

echo ""
echo "🎉 Environment ready!"
echo "📝 Usage:"
echo "   python pdf_table_extractor.py your_document.pdf"
echo ""
echo "💡 To deactivate: deactivate" 