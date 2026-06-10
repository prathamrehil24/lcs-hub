#!/usr/bin/env python3
"""
Classification Cache Demo

Demonstrates the classification cache system and cost savings.
"""

import sys
from pathlib import Path

# Add icc-xml-api to path
backend_path = Path(__file__).parent.parent / "services" / "icc-xml-api"
sys.path.insert(0, str(backend_path))

from app.utils.classification_cache import get_classification_cache


def main():
    print("╔═══════════════════════════════════════════════════════════╗")
    print("║        Classification Cache System Demo                   ║")
    print("╚═══════════════════════════════════════════════════════════╝\n")
    
    cache = get_classification_cache()
    
    # Get statistics
    stats = cache.get_stats()
    
    print("─" * 60)
    print("CACHE STATISTICS")
    print("─" * 60)
    print(f"Total Cached Files: {stats['total_cached']}")
    print(f"Total Cost Saved: ${stats['total_cost_saved']:.4f}")
    print(f"Cache Directory: {stats['cache_directory']}")
    
    if stats['oldest_cache']:
        print(f"Oldest Cache: {stats['oldest_cache']}")
    if stats['newest_cache']:
        print(f"Newest Cache: {stats['newest_cache']}")
    
    print("─" * 60)
    print()
    
    # List cached files
    cached_files = cache.list_cached()
    
    if cached_files:
        print("CACHED FILES:")
        print("─" * 60)
        print(f"{'File Name':<40} {'Cost':<12} {'Cached'}")
        print("─" * 60)
        
        for file_info in cached_files:
            filename = file_info.get('file_name', 'Unknown')
            cost = file_info.get('classification_stats', {}).get('total_cost', 0)
            cached_at = file_info.get('cached_at', '')[:19]  # Trim to datetime
            
            # Truncate long filenames
            if len(filename) > 37:
                filename = filename[:34] + "..."
            
            print(f"{filename:<40} ${cost:>10.4f} {cached_at}")
        
        print("─" * 60)
        print(f"\nTotal: {len(cached_files)} cached files\n")
    else:
        print("No cached files yet.\n")
    
    # Instructions
    print("─" * 60)
    print("HOW IT WORKS")
    print("─" * 60)
    print("1. Upload same XML file twice:")
    print("   - First upload: AI classification runs (~$0.01-$0.20)")
    print("   - Second upload: Uses cache ($0.00!)")
    print()
    print("2. Cache key based on file content (SHA256)")
    print("   - Same content = cache hit (even if filename different)")
    print("   - Different content = cache miss")
    print()
    print("3. Cache persists across restarts")
    print("   - Survives server restarts")
    print("   - Deleted only when you manually clear cache")
    print("─" * 60)
    print()
    
    # Cost savings calculation
    if stats['total_cached'] > 0:
        avg_cost = stats['total_cost_saved'] / stats['total_cached']
        print("💰 COST SAVINGS ANALYSIS")
        print("─" * 60)
        print(f"Average cost per file: ${avg_cost:.4f}")
        print(f"If processed twice each: ${stats['total_cost_saved'] * 2:.4f}")
        print(f"With cache savings: ${stats['total_cost_saved']:.4f}")
        print(f"Total saved: ${stats['total_cost_saved']:.4f} ✅")
        print("─" * 60)
        print()
    
    # Management
    print("📋 CACHE MANAGEMENT")
    print("─" * 60)
    print("View cache stats:")
    print("  python3 scripts/test_classification_cache.py")
    print()
    print("Use cache (default):")
    print("  curl -X POST http://localhost:8000/api/convert \\")
    print("       -F 'file=@file.xml' -F 'use_cache=true'")
    print()
    print("Force fresh classification:")
    print("  curl -X POST http://localhost:8000/api/convert \\")
    print("       -F 'file=@file.xml' -F 'use_cache=false'")
    print()
    print("Clear all cache:")
    print("  rm -rf cache/classifications/*")
    print("─" * 60)


if __name__ == "__main__":
    main()
