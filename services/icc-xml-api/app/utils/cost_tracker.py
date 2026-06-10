"""
Cost Tracker for AI Token Usage

Tracks and persists token usage and costs for each conversion.
Creates detailed cost reports in JSON and CSV formats.
"""

import json
import csv
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, Optional, List
from decimal import Decimal

from app.core.logging import get_logger

logger = get_logger(__name__)


class CostTracker:
    """
    Tracks AI token usage and costs for conversions.
    
    Pricing (as of May 2026):
    - Claude Sonnet 4: $3/1M input tokens, $15/1M output tokens
    - GPT-4: $10/1M input tokens, $30/1M output tokens
    """
    
    # Model pricing (USD per 1M tokens)
    PRICING = {
        "claude-sonnet-4": {
            "input": 3.00,
            "output": 15.00,
            "name": "Claude Sonnet 4"
        },
        "claude-4-sonnet-20250514": {
            "input": 3.00,
            "output": 15.00,
            "name": "Claude Sonnet 4"
        },
        "gpt-4": {
            "input": 10.00,
            "output": 30.00,
            "name": "GPT-4"
        },
        "gpt-4-turbo": {
            "input": 10.00,
            "output": 30.00,
            "name": "GPT-4 Turbo"
        },
        "gpt-4o": {
            "input": 2.50,
            "output": 10.00,
            "name": "GPT-4o"
        },
        "gpt-4o-mini": {
            "input": 0.15,
            "output": 0.60,
            "name": "GPT-4o Mini"
        },
        "gpt-5-mini": {
            "input": 0.40,
            "output": 1.60,
            "name": "GPT-5 Mini"
        },
        "gpt-5": {
            "input": 2.50,
            "output": 10.00,
            "name": "GPT-5"
        },
    }
    
    def __init__(
        self,
        output_dir: Optional[Path] = None,
        model: str = "claude-sonnet-4"
    ):
        """
        Initialize cost tracker.
        
        Args:
            output_dir: Directory to store cost reports (defaults to outputs/costs/)
            model: AI model being used
        """
        self.output_dir = output_dir or Path("outputs/costs")
        self.output_dir.mkdir(parents=True, exist_ok=True)
        
        self.model = model
        self.pricing = self.PRICING.get(model, self.PRICING["claude-sonnet-4"])
        
        logger.info(f"CostTracker initialized for {self.pricing['name']}")
    
    def calculate_cost(
        self,
        input_tokens: int,
        output_tokens: int,
        model: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Calculate cost for token usage.
        
        Args:
            input_tokens: Number of input tokens
            output_tokens: Number of output tokens
            model: Model name (overrides default)
            
        Returns:
            Dictionary with cost breakdown
        """
        pricing = self.PRICING.get(model, self.pricing) if model else self.pricing
        
        input_cost = (input_tokens / 1_000_000) * pricing["input"]
        output_cost = (output_tokens / 1_000_000) * pricing["output"]
        total_cost = input_cost + output_cost
        total_tokens = input_tokens + output_tokens
        
        return {
            "model": pricing["name"],
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": total_tokens,
            "input_cost_usd": round(input_cost, 6),
            "output_cost_usd": round(output_cost, 6),
            "total_cost_usd": round(total_cost, 6),
            "cost_per_1k_tokens": round((total_cost / total_tokens * 1000), 6) if total_tokens > 0 else 0
        }
    
    def create_conversion_report(
        self,
        job_id: str,
        input_filename: str,
        conversion_stats: Dict[str, Any],
        save_to_file: bool = True
    ) -> Dict[str, Any]:
        """
        Create detailed cost report for a conversion.
        
        Args:
            job_id: Conversion job ID
            input_filename: Name of input file
            conversion_stats: Statistics from conversion pipeline
            save_to_file: Whether to save report to file
            
        Returns:
            Complete cost report
        """
        timestamp = datetime.utcnow().isoformat()
        
        # Extract token usage from classifier stats
        classifier_stats = conversion_stats.get("classifier", {})

        # Cache hit — no API calls were made for this run; cost is $0
        if classifier_stats.get("from_cache"):
            input_tokens = output_tokens = total_tokens = 0
            total_cost = 0.0
            api_calls  = 0
        else:
            input_tokens  = classifier_stats.get("total_input_tokens", 0)
            output_tokens = classifier_stats.get("total_output_tokens", 0)
            total_tokens  = classifier_stats.get("total_tokens_used", 0) or (input_tokens + output_tokens)
            total_cost    = classifier_stats.get("total_cost", 0.0)
            api_calls     = classifier_stats.get("total_api_calls", 0)

            # Back-calculate the input/output split when only the total is available
            # (happens for legacy classification caches saved before split tracking was added).
            if input_tokens == 0 and output_tokens == 0 and total_tokens > 0 and total_cost > 0:
                model_id = classifier_stats.get("model") or self.model
                pricing  = self.PRICING.get(model_id, self.pricing)
                ir, or_  = pricing["input"], pricing["output"]
                if abs(or_ - ir) > 0.001:
                    out_est = (total_cost * 1_000_000 - total_tokens * ir) / (or_ - ir)
                    output_tokens = max(0, min(int(round(out_est)), total_tokens))
                    input_tokens  = total_tokens - output_tokens
                    logger.info(
                        f"Back-calculated token split for {job_id} using {model_id} pricing: "
                        f"{input_tokens} in + {output_tokens} out"
                    )
                else:
                    input_tokens = total_tokens


        # Build detailed report
        report = {
            "job_id": job_id,
            "timestamp": timestamp,
            "input_file": input_filename,
            "model": self.pricing["name"],

            # Token usage — "input" and "output" keys are read by the API endpoint
            "tokens": {
                "input": input_tokens,
                "output": output_tokens,
                "total": total_tokens,
                "api_calls": api_calls,
                "avg_tokens_per_call": round(total_tokens / api_calls, 2) if api_calls > 0 else 0
            },
            
            # Cost breakdown
            "costs": {
                "total_usd": round(total_cost, 6),
                "cost_per_api_call": round(total_cost / api_calls, 6) if api_calls > 0 else 0,
                "pricing": {
                    "input_per_1m": self.pricing["input"],
                    "output_per_1m": self.pricing["output"]
                }
            },
            
            # Pipeline statistics
            "pipeline": {
                "parser": conversion_stats.get("parser", {}),
                "normalizer": conversion_stats.get("normalizer", {}),
                "classifier": {
                    "elements_classified": classifier_stats.get("elements_classified", 0),
                    "batches_processed": classifier_stats.get("batches_processed", 0),
                    "duration_seconds": classifier_stats.get("duration_seconds", 0)
                },
                "transformer": conversion_stats.get("transformer", {}),
                "validator": conversion_stats.get("validator", {})
            },
            
            # Summary
            "summary": {
                "status": "completed",
                "total_elements": conversion_stats.get("parser", {}).get("total_elements", 0),
                "processing_time_seconds": sum([
                    conversion_stats.get("parser", {}).get("duration_seconds", 0),
                    conversion_stats.get("normalizer", {}).get("duration_seconds", 0),
                    classifier_stats.get("duration_seconds", 0),
                    conversion_stats.get("transformer", {}).get("duration_seconds", 0),
                    conversion_stats.get("validator", {}).get("duration_seconds", 0)
                ])
            }
        }
        
        if save_to_file:
            self._save_json_report(job_id, report)
            self._append_to_csv_log(report)
        
        logger.info(
            f"Cost report for {job_id}: {input_tokens} in + {output_tokens} out "
            f"= {total_tokens} tokens, ${total_cost:.6f} ({api_calls} API calls)"
        )
        
        return report
    
    def _save_json_report(self, job_id: str, report: Dict[str, Any]):
        """Save detailed JSON report for a conversion."""
        filename = self.output_dir / f"{job_id}_cost_report.json"
        
        with open(filename, 'w') as f:
            json.dump(report, f, indent=2)
        
        logger.info(f"Saved cost report to {filename}")
    
    def _append_to_csv_log(self, report: Dict[str, Any]):
        """Append conversion to CSV log file."""
        csv_file = self.output_dir / "conversion_costs.csv"
        
        # Check if file exists to determine if we need headers
        write_header = not csv_file.exists()
        
        with open(csv_file, 'a', newline='') as f:
            writer = csv.writer(f)
            
            if write_header:
                writer.writerow([
                    "Timestamp",
                    "Job ID",
                    "Input File",
                    "Model",
                    "Total Tokens",
                    "API Calls",
                    "Total Cost (USD)",
                    "Cost per Call (USD)",
                    "Elements Classified",
                    "Processing Time (s)",
                    "Status"
                ])
            
            writer.writerow([
                report["timestamp"],
                report["job_id"],
                report["input_file"],
                report["model"],
                report["tokens"]["total"],
                report["tokens"]["api_calls"],
                f"${report['costs']['total_usd']:.6f}",
                f"${report['costs']['cost_per_api_call']:.6f}",
                report["pipeline"]["classifier"]["elements_classified"],
                report["summary"]["processing_time_seconds"],
                report["summary"]["status"]
            ])
        
        logger.debug(f"Appended to CSV log: {csv_file}")
    
    def get_total_costs(self) -> Dict[str, Any]:
        """
        Get total costs across all conversions.
        
        Returns:
            Dictionary with cumulative statistics
        """
        csv_file = self.output_dir / "conversion_costs.csv"
        
        if not csv_file.exists():
            return {
                "total_conversions": 0,
                "total_tokens": 0,
                "total_cost_usd": 0.0,
                "avg_cost_per_conversion": 0.0
            }
        
        total_conversions = 0
        total_tokens = 0
        total_cost = 0.0
        
        with open(csv_file, 'r') as f:
            reader = csv.DictReader(f)
            for row in reader:
                total_conversions += 1
                total_tokens += int(row["Total Tokens"])
                # Remove $ and parse
                cost_str = row["Total Cost (USD)"].replace("$", "")
                total_cost += float(cost_str)
        
        return {
            "total_conversions": total_conversions,
            "total_tokens": total_tokens,
            "total_cost_usd": round(total_cost, 6),
            "avg_cost_per_conversion": round(total_cost / total_conversions, 6) if total_conversions > 0 else 0.0,
            "avg_tokens_per_conversion": round(total_tokens / total_conversions, 2) if total_conversions > 0 else 0
        }
    
    def generate_summary_report(self) -> str:
        """
        Generate a human-readable summary report.
        
        Returns:
            Formatted summary string
        """
        totals = self.get_total_costs()
        
        report = f"""
╔══════════════════════════════════════════════════════════════╗
║           AI Token Usage & Cost Summary Report               ║
╚══════════════════════════════════════════════════════════════╝

Total Conversions: {totals['total_conversions']}
Total Tokens Used: {totals['total_tokens']:,}
Total Cost: ${totals['total_cost_usd']:.6f}

Average per Conversion:
  - Tokens: {totals['avg_tokens_per_conversion']:,.2f}
  - Cost: ${totals['avg_cost_per_conversion']:.6f}

Model: {self.pricing['name']}
Pricing: ${self.pricing['input']}/1M input, ${self.pricing['output']}/1M output

Report Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}
═══════════════════════════════════════════════════════════════
"""
        return report


# Global cost tracker instance — initialised with the configured default model
def _make_default_cost_tracker() -> "CostTracker":
    try:
        from app.core.config import settings
        return CostTracker(model=settings.ai_model)
    except Exception:
        return CostTracker()

cost_tracker = _make_default_cost_tracker()


def track_conversion_cost(
    job_id: str,
    input_filename: str,
    conversion_stats: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Convenience function to track conversion cost.
    
    Args:
        job_id: Job ID
        input_filename: Input filename
        conversion_stats: Conversion statistics
        
    Returns:
        Cost report
    """
    return cost_tracker.create_conversion_report(
        job_id=job_id,
        input_filename=input_filename,
        conversion_stats=conversion_stats
    )
