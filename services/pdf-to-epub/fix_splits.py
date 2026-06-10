import re
import json

def apply_smart_merge(raw_sections):
    if not raw_sections:
        return []
        
    merged = []
    for sec in raw_sections:
        if not merged:
            merged.append(sec)
            continue
            
        prev = merged[-1]
        prev_len = prev['endPage'] - prev['startPage'] + 1
        
        # We only merge bodymatter sections
        if prev['type'] == 'bodymatter' and sec['type'] == 'bodymatter':
            # Check if current section title is a strong chapter indicator
            is_strong_chapter = bool(re.match(r'^(chapter|part|section|appendix|book)\b', sec['title'], re.IGNORECASE))
            
            # Check if previous section was very short
            if prev_len <= 2 and not is_strong_chapter:
                # Merge into previous
                prev['endPage'] = sec['endPage']
                continue
                
        merged.append(sec)
        
    return merged

# Test
raw_sections = [
    {"title": "Title", "type": "bodymatter", "startPage": 1, "endPage": 1},
    {"title": "Something else", "type": "bodymatter", "startPage": 2, "endPage": 2},
    {"title": "Chapter 2", "type": "bodymatter", "startPage": 3, "endPage": 10}
]
print(json.dumps(apply_smart_merge(raw_sections), indent=2))
