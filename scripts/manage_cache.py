#!/usr/bin/env python3
"""
Classification Cache Manager CLI

Command-line tool for managing classification cache.
"""

import sys
import argparse
from pathlib import Path
from datetime import datetime

# Add icc-xml-api to path
backend_path = Path(__file__).parent.parent / "services" / "icc-xml-api"
sys.path.insert(0, str(backend_path))

from app.utils.classification_cache import ClassificationCache


def list_cache(verbose=False):
    """List all cached files."""
    # Use explicit path from project root
    cache_dir = Path(__file__).parent.parent / "cache" / "classifications"
    cache = ClassificationCache(cache_dir=cache_dir)
    cached_files = cache.list_cached()
    
    if not cached_files:
        print("No cached files found.\n")
        return
    
    print(f"\n{'='*80}")
    print(f"CACHED CLASSIFICATION FILES ({len(cached_files)} total)")
    print(f"{'='*80}\n")
    
    if verbose:
        # Detailed view
        for i, file_info in enumerate(cached_files, 1):
            cache_key = file_info.get("cache_key", "")
            filename = file_info.get("file_name", "Unknown")
            cached_at = file_info.get("cached_at", "")
            stats = file_info.get("classification_stats", {})
            
            print(f"{i}. {filename}")
            print(f"   Cache Key: {cache_key[:16]}...")
            print(f"   Cached At: {cached_at}")
            print(f"   Tokens: {stats.get('total_tokens_used', 0):,}")
            print(f"   Cost: ${stats.get('total_cost', 0):.4f}")
            print(f"   API Calls: {stats.get('total_api_calls', 0)}")
            print(f"   Elements: {stats.get('elements_classified', 0)}")
            print()
    else:
        # Compact view
        print(f"{'#':<4} {'File Name':<45} {'Key':<15} {'Cost':<10} {'Cached'}")
        print(f"{'-'*80}")
        
        for i, file_info in enumerate(cached_files, 1):
            cache_key = file_info.get("cache_key", "")
            filename = file_info.get("file_name", "Unknown")
            cached_at = file_info.get("cached_at", "")[:10]  # Date only
            cost = file_info.get("classification_stats", {}).get("total_cost", 0)
            
            # Truncate long filenames
            if len(filename) > 42:
                filename = filename[:39] + "..."
            
            print(f"{i:<4} {filename:<45} {cache_key[:12]:<15} ${cost:>8.4f} {cached_at}")
        
        print(f"{'-'*80}")
        print(f"Total: {len(cached_files)} cached files\n")
        print("Use --verbose for detailed view\n")


def show_stats():
    """Show cache statistics."""
    cache_dir = Path(__file__).parent.parent / "cache" / "classifications"
    cache = ClassificationCache(cache_dir=cache_dir)
    stats = cache.get_stats()
    
    print(f"\n{'='*80}")
    print(f"CLASSIFICATION CACHE STATISTICS")
    print(f"{'='*80}\n")
    
    print(f"Total Cached Files: {stats['total_cached']}")
    print(f"Total Cost Saved: ${stats['total_cost_saved']:.4f}")
    print(f"Cache Directory: {stats['cache_directory']}")
    
    if stats.get('oldest_cache'):
        print(f"Oldest Cache: {stats['oldest_cache']}")
    if stats.get('newest_cache'):
        print(f"Newest Cache: {stats['newest_cache']}")
    
    print()


def delete_cache(cache_key: str):
    """Delete a specific cache entry."""
    cache_dir = Path(__file__).parent.parent / "cache" / "classifications"
    cache = ClassificationCache(cache_dir=cache_dir)
    
    # Find matching cache
    cached_files = cache.list_cached()
    matching = [f for f in cached_files if f["cache_key"].startswith(cache_key)]
    
    if not matching:
        print(f"❌ No cache found with key starting with: {cache_key}\n")
        return False
    
    if len(matching) > 1:
        print(f"❌ Ambiguous key: {len(matching)} caches start with '{cache_key}':")
        for f in matching:
            print(f"   - {f['file_name']} ({f['cache_key'][:16]}...)")
        print("\nPlease provide more characters of the key.\n")
        return False
    
    # Single match - delete it
    file_info = matching[0]
    full_key = file_info["cache_key"]
    filename = file_info["file_name"]
    cost = file_info.get("classification_stats", {}).get("total_cost", 0)
    
    print(f"\nDeleting cache:")
    print(f"  File: {filename}")
    print(f"  Key: {full_key[:16]}...")
    print(f"  Cost: ${cost:.4f}")
    
    # Confirm
    response = input("\nAre you sure? (y/N): ")
    if response.lower() != 'y':
        print("Cancelled.\n")
        return False
    
    success = cache.delete(full_key)
    
    if success:
        print(f"✓ Cache deleted successfully.\n")
        print(f"  Next upload of this file will run fresh AI classification.\n")
        return True
    else:
        print(f"❌ Failed to delete cache.\n")
        return False


def clear_all():
    """Clear all cache."""
    cache_dir = Path(__file__).parent.parent / "cache" / "classifications"
    cache = ClassificationCache(cache_dir=cache_dir)
    cached_files = cache.list_cached()
    
    if not cached_files:
        print("No cached files to delete.\n")
        return
    
    print(f"\n⚠️  WARNING: About to delete ALL {len(cached_files)} cached files!")
    print(f"   Total cost saved: ${cache.get_stats()['total_cost_saved']:.4f}\n")
    
    response = input("Type 'DELETE ALL' to confirm: ")
    if response != 'DELETE ALL':
        print("Cancelled.\n")
        return
    
    deleted = 0
    failed = 0
    
    for file_info in cached_files:
        if cache.delete(file_info["cache_key"]):
            deleted += 1
        else:
            failed += 1
    
    print(f"\n✓ Deleted {deleted} cached files")
    if failed > 0:
        print(f"❌ Failed to delete {failed} files")
    print()


def main():
    parser = argparse.ArgumentParser(
        description="Classification Cache Manager",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # List all cached files
  python3 manage_cache.py list
  
  # Show detailed statistics
  python3 manage_cache.py stats
  
  # Delete specific cache (use first 12 chars of key)
  python3 manage_cache.py delete 3a2f5b8c1d4e
  
  # Clear all cache
  python3 manage_cache.py clear
  
  # List with full details
  python3 manage_cache.py list --verbose
        """
    )
    
    subparsers = parser.add_subparsers(dest='command', help='Command to execute')
    
    # List command
    list_parser = subparsers.add_parser('list', help='List cached files')
    list_parser.add_argument('-v', '--verbose', action='store_true', help='Show detailed information')
    
    # Stats command
    subparsers.add_parser('stats', help='Show cache statistics')
    
    # Delete command
    delete_parser = subparsers.add_parser('delete', help='Delete specific cache')
    delete_parser.add_argument('cache_key', help='Cache key (first 12+ characters)')
    
    # Clear command
    subparsers.add_parser('clear', help='Clear all cache')
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        return
    
    if args.command == 'list':
        list_cache(verbose=args.verbose)
    elif args.command == 'stats':
        show_stats()
    elif args.command == 'delete':
        delete_cache(args.cache_key)
    elif args.command == 'clear':
        clear_all()


if __name__ == "__main__":
    main()
