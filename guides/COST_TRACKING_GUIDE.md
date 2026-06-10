# Cost Tracking Integration - Quick Reference

## What Was Added

I've added comprehensive token usage and cost tracking to your conversion pipeline:

### 1. New Module: `cost_tracker.py`
Location: `/backend/app/utils/cost_tracker.py`

Features:
- Tracks AI token usage (input/output tokens)
- Calculates costs based on model pricing
- Generates detailed JSON reports per conversion
- Maintains cumulative CSV log
- Provides summary statistics

### 2. Integration Points

**Orchestrator** (`backend/app/pipeline/orchestrator.py`):
- Automatically tracks costs after each successful conversion
- Adds cost report to pipeline state
- Logs token usage and costs

**API Endpoint** (`backend/app/api/endpoints/conversion.py`):
- Includes cost data in job statistics
- Returns token counts and costs in API responses

### 3. Generated Files

For each conversion:
- **JSON Report**: `outputs/costs/{job_id}_cost_report.json`
  - Detailed breakdown with tokens, costs, timing
  
- **CSV Log**: `outputs/costs/conversion_costs.csv`
  - Running log of all conversions
  - Easy to import into Excel/Google Sheets

## How to Use

### View Cost for a Conversion

```bash
# Via API
curl http://localhost:8000/api/jobs/{job_id}

# Response includes:
{
  "statistics": {
    "tokens_used": 15000,
    "total_cost_usd": 0.035,
    "cost_report": { ... }
  }
}
```

### View All Costs

```bash
# CSV log
cat backend/outputs/costs/conversion_costs.csv

# Python
python3 << 'EOF'
from backend.app.utils.cost_tracker import cost_tracker

# Get totals
totals = cost_tracker.get_total_costs()
print(f"Total conversions: {totals['total_conversions']}")
print(f"Total tokens: {totals['total_tokens']:,}")
print(f"Total cost: ${totals['total_cost_usd']:.6f}")

# Print formatted summary
print(cost_tracker.generate_summary_report())
EOF
```

### Generate Report

```python
from app.utils.cost_tracker import track_conversion_cost

# After a conversion
cost_report = track_conversion_cost(
    job_id="abc-123",
    input_filename="document.xml",
    conversion_stats=stats  # From pipeline
)

print(f"Cost: ${cost_report['costs']['total_usd']:.6f}")
print(f"Tokens: {cost_report['tokens']['total']:,}")
```

## Cost Structure

### Per Conversion
```
Input Tokens × $3/1M = Input Cost
Output Tokens × $15/1M = Output Cost
─────────────────────────────────
Total Cost (USD)
```

### Example Costs
- Small (50 KB): ~$0.01-$0.05
- Medium (200 KB): ~$0.05-$0.20  
- Large (1 MB): ~$0.20-$1.00

## Integration Status

✅ **Complete**:
- Cost tracker module
- Orchestrator integration
- API endpoint updates
- Report generation
- CSV logging

🔄 **Automatic**:
- Tracking happens for every conversion
- No manual intervention needed
- Reports saved automatically

## Files Modified

1. `/backend/app/utils/cost_tracker.py` - NEW
2. `/backend/app/pipeline/orchestrator.py` - Updated
3. `/backend/app/api/endpoints/conversion.py` - Updated
4. `/backend/outputs/costs/` - NEW directory

## Next Steps

1. Run a test conversion
2. Check `outputs/costs/` for reports
3. Monitor `conversion_costs.csv`
4. Set up budget alerts if needed

## Support

All cost tracking is automatic. Check the logs if costs aren't appearing:
```bash
tail -f backend/logs/app.log | grep -i "cost"
```
