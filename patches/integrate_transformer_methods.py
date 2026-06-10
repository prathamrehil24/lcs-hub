#!/usr/bin/env python3
"""
Automatic Integration Script for ICC XML 2.0 Transformer Methods

This script inserts the new transformation methods from NEW_TRANSFORMER_METHODS.py
into backend/app/pipeline/transformer.py at the correct location.

Usage:
    python3 integrate_transformer_methods.py
"""

import re
from pathlib import Path

def integrate_methods():
    """Integrate new methods into transformer.py"""
    
    # File paths
    base_dir = Path(__file__).parent
    new_methods_file = base_dir / "NEW_TRANSFORMER_METHODS.py"
    transformer_file = base_dir / "backend/app/pipeline/transformer.py"
    backup_file = base_dir / "backend/app/pipeline/transformer_pre_integration_backup.py"
    
    # Check files exist
    if not new_methods_file.exists():
        print(f"❌ Error: {new_methods_file} not found")
        return False
    
    if not transformer_file.exists():
        print(f"❌ Error: {transformer_file} not found")
        return False
    
    # Read new methods
    print("📖 Reading new methods...")
    with open(new_methods_file, 'r') as f:
        new_methods_content = f.read()
    
    # Extract just the methods (skip the header comments)
    methods_start = new_methods_content.find('    def set_source_xml')
    if methods_start == -1:
        print("❌ Error: Could not find methods in NEW_TRANSFORMER_METHODS.py")
        return False
    
    methods_to_insert = new_methods_content[methods_start:]
    
    # Read transformer.py
    print("📖 Reading transformer.py...")
    with open(transformer_file, 'r') as f:
        transformer_content = f.read()
    
    # Create backup
    print(f"💾 Creating backup at {backup_file}...")
    with open(backup_file, 'w') as f:
        f.write(transformer_content)
    
    # Find insertion point (after __init__ method)
    # Look for the line: self.metadata = {}  # Extracted metadata
    insertion_marker = "self.metadata = {}  # Extracted metadata"
    
    if insertion_marker not in transformer_content:
        print("❌ Error: Could not find insertion point in transformer.py")
        print("   Looking for:", insertion_marker)
        return False
    
    # Split content at insertion point
    parts = transformer_content.split(insertion_marker)
    if len(parts) != 2:
        print(f"❌ Error: Found {len(parts)-1} occurrences of marker (expected 1)")
        return False
    
    # Find the end of __init__ (next method definition or class end)
    after_init = parts[1]
    
    # Find next method definition
    next_method_match = re.search(r'\n    def ', after_init)
    if not next_method_match:
        print("❌ Error: Could not find next method after __init__")
        return False
    
    insertion_pos = next_method_match.start()
    
    # Insert new methods
    before_methods = parts[0] + insertion_marker + after_init[:insertion_pos]
    after_methods = after_init[insertion_pos:]
    
    new_content = before_methods + '\n\n' + methods_to_insert + '\n' + after_methods
    
    # Write updated file
    print(f"✍️  Writing updated transformer.py...")
    with open(transformer_file, 'w') as f:
        f.write(new_content)
    
    # Verify
    print("✅ Integration complete!")
    print(f"   Backup saved to: {backup_file}")
    print(f"   Methods inserted: {len(re.findall(r'    def ', methods_to_insert))}")
    
    # Show what was added
    method_names = re.findall(r'    def (\w+)\(', methods_to_insert)
    print("\n📋 Methods added:")
    for name in method_names:
        print(f"   • {name}()")
    
    return True

if __name__ == "__main__":
    print("=" * 60)
    print("ICC XML 2.0 Transformer Methods Integration")
    print("=" * 60)
    print()
    
    success = integrate_methods()
    
    print()
    if success:
        print("✅ SUCCESS! Next steps:")
        print("   1. Review the changes in transformer.py")
        print("   2. Run tests: python3 -m pytest tests/")
        print("   3. Try a conversion with your sample file")
        print()
        print("   If something goes wrong, restore from backup:")
        print("   cp backend/app/pipeline/transformer_pre_integration_backup.py backend/app/pipeline/transformer.py")
    else:
        print("❌ FAILED! Integration unsuccessful.")
        print("   Please check the error messages above.")
        print("   You may need to integrate manually (see QUICK_START.md)")
    
    print()
    print("=" * 60)
