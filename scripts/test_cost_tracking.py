#!/usr/bin/env python3
"""
Test Cost Tracking Integration

This script demonstrates the cost tracking functionality.
Run after performing at least one conversion.
"""

import sys
from pathlib import Path

# Add icc-xml-api to path
backend_path = Path(__file__).parent.parent / "services" / "icc-xml-api"
sys.path.insert(0, str(backend_path))

from app.utils.cost_tracker import cost_tracker


def main():
    print("╔═══════════════════════════════════════════════════════════╗")
    print("║          AI Token Usage & Cost Tracking Demo              ║")
    print("╚═══════════════════════════════════════════════════════════╝\n")
    
    # Check if costs directory exists
    costs_dir = Path("outputs/costs")
    if not costs_dir.exists():
        print(f"❌ Costs directory not found: {costs_dir}")
        print("   Directory will be created automatically on first conversion.")
        return
    
    print(f"✓ Costs directory: {costs_dir}\n")
    
    # Check for CSV log
    csv_file = costs_dir / "conversion_costs.csv"
    if csv_file.exists():
        print(f"✓ CSV log exists: {csv_file}")
        
        # Count entries
        with open(csv_file, 'r') as f:
            lines = f.readlines()
            num_conversions = len(lines) - 1  # Subtract header
        
        print(f"  Number of conversions logged: {num_conversions}\n")
        
        if num_conversions > 0:
            # Get total costs
            totals = cost_tracker.get_total_costs()
            
            print("─" * 60)
            print("CUMULATIVE STATISTICS")
            print("─" * 60)
            print(f"Total Conversions: {totals['total_conversions']}")
            print(f"Total Tokens Used: {totals['total_tokens']:,}")
            print(f"Total Cost: ${totals['total_cost_usd']:.6f}")
            print(f"Average Cost/Conversion: ${totals['avg_cost_per_conversion']:.6f}")
            print(f"Average Tokens/Conversion: {totals['avg_tokens_per_conversion']:,.2f}")
            print("─" * 60)
            print()
            
            # Show recent entries
            print("RECENT CONVERSIONS:")
            print("─" * 60)
            with open(csv_file, 'r') as f:
                lines = f.readlines()
                # Show header
                print(lines[0].strip())
                # Show last 5 entries
                for line in lines[-5:]:
                    print(line.strip())
            print("─" * 60)
            print()
            
            # Generate full summary
            summary = cost_tracker.generate_summary_report()
            print(summary)
        else:
            print("No conversions logged yet.\n")
    else:
        print(f"⚠ CSV log not found: {csv_file}")
        print("  Will be created on first conversion.\n")
    
    # List JSON reports
    json_reports = list(costs_dir.glob("*_cost_report.json"))
    if json_reports:
        print(f"✓ Found {len(json_reports)} detailed JSON reports:")
        for report in json_reports[:5]:  # Show first 5
            print(f"  - {report.name}")
        if len(json_reports) > 5:
            print(f"  ... and {len(json_reports) - 5} more")
        print()
    else:
        print("No JSON reports found yet.\n")
    
    # Instructions
    print("─" * 60)
    print("HOW TO USE")
    print("─" * 60)
    print("1. Run a conversion via API:")
    print("   curl -X POST http://localhost:8000/api/convert \\")
    print("        -F 'file=@sample.xml'")
    print()
    print("2. Check cost in job response:")
    print("   curl http://localhost:8000/api/jobs/{job_id}")
    print()
    print("3. View detailed report:")
    print("   cat outputs/costs/{job_id}_cost_report.json | jq")
    print()
    print("4. Monitor all costs:")
    print("   tail -f outputs/costs/conversion_costs.csv")
    print("─" * 60)


if __name__ == "__main__":
    main()
