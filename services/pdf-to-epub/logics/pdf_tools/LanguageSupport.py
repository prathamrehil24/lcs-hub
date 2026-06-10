"""
Language Support Module for PDF Processing

Provides multi-language dictionary support for dehyphenation and word validation.
Uses pyenchant for spell checking with fallback heuristics for unsupported languages.
"""

from typing import Optional, Dict, List, Tuple
import re


# Language code mappings - maps common language names to enchant codes
LANGUAGE_CODES = {
    # English variants
    'english': 'en_US',
    'en': 'en_US',
    'en_us': 'en_US',
    'en_gb': 'en_GB',
    'en_au': 'en_AU',
    'en_ca': 'en_CA',
    
    # European languages
    'spanish': 'es',
    'es': 'es',
    'es_es': 'es_ES',
    'es_mx': 'es_MX',
    
    'french': 'fr',
    'fr': 'fr',
    'fr_fr': 'fr_FR',
    'fr_ca': 'fr_CA',
    'fr_ch': 'fr_CH',
    
    'german': 'de',
    'de': 'de',
    'de_de': 'de_DE',
    'de_at': 'de_AT',
    'de_ch': 'de_CH',
    
    'italian': 'it',
    'it': 'it',
    'it_it': 'it_IT',
    
    'portuguese': 'pt',
    'pt': 'pt',
    'pt_pt': 'pt_PT',
    'pt_br': 'pt_BR',
    
    'dutch': 'nl',
    'nl': 'nl',
    'nl_nl': 'nl_NL',
    
    'polish': 'pl',
    'pl': 'pl',
    'pl_pl': 'pl_PL',
    
    'russian': 'ru',
    'ru': 'ru',
    'ru_ru': 'ru_RU',
    
    'ukrainian': 'uk',
    'uk': 'uk',
    'uk_ua': 'uk_UA',
    
    'czech': 'cs',
    'cs': 'cs',
    'cs_cz': 'cs_CZ',
    
    'greek': 'el',
    'el': 'el',
    'el_gr': 'el_GR',
    
    'turkish': 'tr',
    'tr': 'tr',
    'tr_tr': 'tr_TR',
    
    'arabic': 'ar',
    'ar': 'ar',
    
    'hebrew': 'he',
    'he': 'he',
    'he_il': 'he_IL',
    
    # Asian languages (limited dictionary support - will use heuristics)
    'hindi': 'hi',
    'hi': 'hi',
    
    'chinese': 'zh',
    'zh': 'zh',
    'zh_cn': 'zh_CN',
    'zh_tw': 'zh_TW',
    
    'japanese': 'ja',
    'ja': 'ja',
    
    'korean': 'ko',
    'ko': 'ko',
    
    # Nordic languages
    'swedish': 'sv',
    'sv': 'sv',
    'sv_se': 'sv_SE',
    
    'norwegian': 'nb',
    'nb': 'nb',
    'nn': 'nn',
    
    'danish': 'da',
    'da': 'da',
    'da_dk': 'da_DK',
    
    'finnish': 'fi',
    'fi': 'fi',
    'fi_fi': 'fi_FI',
    
    # Other
    'hungarian': 'hu',
    'hu': 'hu',
    'hu_hu': 'hu_HU',
    
    'romanian': 'ro',
    'ro': 'ro',
    'ro_ro': 'ro_RO',
    
    'bulgarian': 'bg',
    'bg': 'bg',
    'bg_bg': 'bg_BG',
    
    'croatian': 'hr',
    'hr': 'hr',
    
    'serbian': 'sr',
    'sr': 'sr',
    
    'slovenian': 'sl',
    'sl': 'sl',
    
    'slovak': 'sk',
    'sk': 'sk',
    
    'esperanto': 'eo',
    'eo': 'eo',
    
    'afrikaans': 'af',
    'af': 'af',
    
    'indonesian': 'id',
    'id': 'id',
    
    'malay': 'ms',
    'ms': 'ms',
    
    'vietnamese': 'vi',
    'vi': 'vi',
    
    'thai': 'th',
    'th': 'th',
}

# Languages that typically don't use hyphens for word breaks
# These languages often have words run together or use different break rules
NON_HYPHENATING_LANGUAGES = {
    'zh', 'zh_CN', 'zh_TW',  # Chinese
    'ja',  # Japanese
    'ko',  # Korean
    'th',  # Thai
    'vi',  # Vietnamese (uses spaces for words)
}

# Common hyphen characters
# - Normal hyphen (0x2D)
# - Soft hyphen (0xAD)
# - Unicode hyphen (0x2010)
# - Non-breaking hyphen (0x2011)
HYPHENS = ('-', '\u00ad', '\u2010', '\u2011')

# Common compound word prefixes by language
COMPOUND_PREFIXES = {
    'en': ['well', 'self', 'ex', 'non', 'anti', 'pre', 'post', 'co', 'mid', 'semi', 'multi', 
           'over', 'under', 'super', 'ultra', 'mega', 're', 'un', 'in', 'dis'],
    'de': ['ab', 'an', 'auf', 'aus', 'bei', 'durch', 'ein', 'gegen', 'hinter', 'in', 
           'mit', 'nach', 'über', 'um', 'unter', 'vor', 'zu', 'zusammen', 'selbst'],
    'fr': ['auto', 'anti', 'co', 'contre', 'demi', 'ex', 'hyper', 'inter', 'micro', 
           'mini', 'multi', 'non', 'para', 'post', 'pré', 'pro', 're', 'semi', 'sous', 
           'super', 'sur', 'ultra'],
    'es': ['auto', 'anti', 'co', 'contra', 'ex', 'hiper', 'inter', 'micro', 'mini', 
           'multi', 'neo', 'para', 'post', 'pre', 'pro', 're', 'semi', 'sub', 'super', 
           'ultra', 'vice'],
    'it': ['anti', 'auto', 'co', 'contra', 'ex', 'iper', 'inter', 'micro', 'mini', 
           'multi', 'neo', 'para', 'post', 'pre', 'pro', 're', 'semi', 'sotto', 'super', 
           'ultra'],
    'pt': ['anti', 'auto', 'co', 'contra', 'ex', 'hiper', 'inter', 'micro', 'mini', 
           'multi', 'neo', 'para', 'pós', 'pré', 'pro', 're', 'semi', 'sub', 'super', 
           'ultra'],
    'nl': ['aan', 'achter', 'af', 'bij', 'door', 'in', 'mee', 'na', 'om', 'onder', 
           'op', 'over', 'tegen', 'toe', 'uit', 'voor', 'zelf'],
    'pl': ['anty', 'arcy', 'bez', 'do', 'eks', 'hiper', 'inter', 'kontr', 'między', 
           'mini', 'na', 'nad', 'nie', 'o', 'ob', 'od', 'po', 'pod', 'poza', 'prze', 
           'przed', 'przy', 'roz', 'samo', 'super', 'u', 'w', 'współ', 'wy', 'z', 'za'],
    'ru': ['авто', 'анти', 'архи', 'без', 'в', 'вне', 'до', 'за', 'из', 'меж', 'между', 
           'на', 'над', 'не', 'о', 'об', 'от', 'пере', 'по', 'под', 'пол', 'после', 
           'пост', 'пре', 'пред', 'при', 'про', 'псевдо', 'раз', 'рас', 'с', 'сверх', 
           'суб', 'супер', 'ультра', 'экс'],
}


# =============================================================================
# MULTILINGUAL SECTION/HEADING KEYWORDS
# =============================================================================
# Keywords used to detect section types (chapter, part, appendix, index, etc.)
# These are used for semantic section type detection when font-based detection
# finds headings but needs to categorize them as frontmatter, bodymatter, or backmatter.

# Chapter/Part keywords by language (case-insensitive matching)
# fmt: off
CHAPTER_KEYWORDS = {
    # English
    'en': ['chapter', 'part', 'section', 'book', 'volume', 'act', 'scene'],
    
    # Italian
    'it': ['capitolo', 'parte', 'sezione', 'volume', 'libro', 'atto', 'scena',
           'cap', 'cap.', 'parte'],
    
    # French  
    'fr': ['chapitre', 'partie', 'section', 'volume', 'livre', 'acte', 'scène',
           'chap', 'chap.'],
    
    # German
    'de': ['kapitel', 'teil', 'abschnitt', 'band', 'buch', 'akt', 'szene',
           'kap', 'kap.'],
    
    # Spanish
    'es': ['capítulo', 'capitulo', 'parte', 'sección', 'seccion', 'volumen', 
           'libro', 'acto', 'escena', 'cap', 'cap.'],
    
    # Portuguese
    'pt': ['capítulo', 'capitulo', 'parte', 'seção', 'secao', 'volume', 
           'livro', 'ato', 'cena', 'cap', 'cap.'],
    
    # Dutch
    'nl': ['hoofdstuk', 'deel', 'sectie', 'boek', 'volume', 'akte', 'scène'],
    
    # Polish
    'pl': ['rozdział', 'rozdzial', 'część', 'czesc', 'sekcja', 'tom', 'księga', 
           'ksiega', 'akt', 'scena'],
    
    # Russian
    'ru': ['глава', 'часть', 'раздел', 'том', 'книга', 'акт', 'сцена'],
    
    # Ukrainian
    'uk': ['глава', 'частина', 'розділ', 'том', 'книга', 'акт', 'сцена'],
    
    # Czech
    'cs': ['kapitola', 'část', 'oddíl', 'svazek', 'kniha', 'akt', 'scéna'],
    
    # Greek
    'el': ['κεφάλαιο', 'μέρος', 'ενότητα', 'τόμος', 'βιβλίο', 'πράξη', 'σκηνή'],
    
    # Turkish
    'tr': ['bölüm', 'kısım', 'fasıl', 'kitap', 'cilt', 'perde', 'sahne'],
    
    # Swedish
    'sv': ['kapitel', 'del', 'avsnitt', 'volym', 'bok', 'akt', 'scen'],
    
    # Norwegian
    'nb': ['kapittel', 'del', 'avsnitt', 'bind', 'bok', 'akt', 'scene'],
    'nn': ['kapittel', 'del', 'avsnitt', 'bind', 'bok', 'akt', 'scene'],
    
    # Danish
    'da': ['kapitel', 'del', 'afsnit', 'bind', 'bog', 'akt', 'scene'],
    
    # Finnish
    'fi': ['luku', 'osa', 'jakso', 'nide', 'kirja', 'näytös', 'kohtaus'],
    
    # Hungarian
    'hu': ['fejezet', 'rész', 'szakasz', 'kötet', 'könyv', 'felvonás', 'jelenet'],
    
    # Romanian
    'ro': ['capitol', 'parte', 'secțiune', 'sectiune', 'volum', 'carte', 
           'act', 'scenă', 'scena'],
    
    # Croatian/Serbian/Bosnian
    'hr': ['poglavlje', 'dio', 'odjeljak', 'svezak', 'knjiga', 'čin', 'scena'],
    'sr': ['поглавље', 'део', 'одељак', 'том', 'књига', 'чин', 'сцена'],
    
    # Bulgarian
    'bg': ['глава', 'част', 'раздел', 'том', 'книга', 'акт', 'сцена'],
    
    # Japanese (romaji and common patterns)
    'ja': ['章', '第', '部', '巻', '編', '節'],
    
    # Chinese
    'zh': ['章', '第', '部', '卷', '节', '篇'],
    
    # Korean
    'ko': ['장', '부', '권', '절', '편'],
    
    # Arabic
    'ar': ['فصل', 'جزء', 'قسم', 'مجلد', 'باب', 'فصل'],
    
    # Hebrew
    'he': ['פרק', 'חלק', 'סעיף', 'כרך', 'ספר', 'מערכה', 'תמונה'],
}

# Front matter keywords by language (preface, introduction, foreword, contents, etc.)
FRONTMATTER_KEYWORDS = {
    # English
    'en': ['preface', 'foreword', 'introduction', 'prologue', 'contents', 
           'table of contents', 'acknowledgements', 'acknowledgments', 
           'dedication', 'epigraph', 'list of', 'about the author', 'about the book'],
    
    # Italian
    'it': ['prefazione', 'premessa', 'introduzione', 'prologo', 'indice', 
           'sommario', 'ringraziamenti', 'dedica', 'epigrafe', 'elenco',
           'nota dell\'autore', 'nota dell\'editore', 'avvertenza'],
    
    # French
    'fr': ['préface', 'preface', 'avant-propos', 'introduction', 'prologue', 
           'sommaire', 'table des matières', 'remerciements', 'dédicace', 
           'épigraphe', 'liste de', 'liste des', 'avertissement'],
    
    # German
    'de': ['vorwort', 'einleitung', 'einführung', 'prolog', 'inhaltsverzeichnis', 
           'inhalt', 'danksagung', 'widmung', 'epigraph', 'verzeichnis', 
           'vorbemerkung', 'geleitwort'],
    
    # Spanish
    'es': ['prefacio', 'prólogo', 'prologo', 'introducción', 'introduccion', 
           'índice', 'indice', 'contenido', 'agradecimientos', 'dedicatoria', 
           'epígrafe', 'lista de', 'nota del autor', 'advertencia'],
    
    # Portuguese
    'pt': ['prefácio', 'prefacio', 'prólogo', 'prologo', 'introdução', 
           'introducao', 'índice', 'indice', 'sumário', 'sumario', 
           'agradecimentos', 'dedicatória', 'dedicatoria', 'epígrafe', 
           'lista de', 'nota do autor'],
    
    # Dutch
    'nl': ['voorwoord', 'inleiding', 'proloog', 'inhoud', 'inhoudsopgave', 
           'dankwoord', 'opdracht', 'epigraf', 'lijst'],
    
    # Polish
    'pl': ['przedmowa', 'wstęp', 'wstep', 'wprowadzenie', 'prolog', 'spis treści', 
           'spis tresci', 'podziękowania', 'podziekowania', 'dedykacja', 
           'motto', 'wykaz'],
    
    # Russian
    'ru': ['предисловие', 'введение', 'пролог', 'оглавление', 'содержание', 
           'благодарности', 'посвящение', 'эпиграф', 'список', 'от автора'],
    
    # Ukrainian
    'uk': ['передмова', 'вступ', 'пролог', 'зміст', 'подяки', 'посвята', 
           'епіграф', 'перелік'],
    
    # Other languages - common patterns
    'cs': ['předmluva', 'úvod', 'prolog', 'obsah', 'poděkování', 'věnování'],
    'el': ['πρόλογος', 'εισαγωγή', 'περιεχόμενα', 'ευχαριστίες', 'αφιέρωση'],
    'tr': ['önsöz', 'giriş', 'prolog', 'içindekiler', 'teşekkür', 'ithaf'],
    'sv': ['förord', 'inledning', 'prolog', 'innehållsförteckning', 'tack', 'tillägnan'],
    'nb': ['forord', 'innledning', 'prolog', 'innholdsfortegnelse', 'takk', 'tilegning'],
    'da': ['forord', 'indledning', 'prolog', 'indholdsfortegnelse', 'tak', 'tilegnelse'],
    'fi': ['esipuhe', 'johdanto', 'prologi', 'sisällysluettelo', 'kiitokset', 'omistus'],
    'hu': ['előszó', 'bevezetés', 'prológus', 'tartalomjegyzék', 'köszönetnyilvánítás'],
    'ro': ['prefață', 'prefata', 'introducere', 'prolog', 'cuprins', 'mulțumiri', 'multumiri'],
    'ja': ['序文', 'はじめに', 'まえがき', '目次', '謝辞'],
    'zh': ['序言', '前言', '引言', '目录', '致谢', '导论'],
    'ko': ['서문', '머리말', '목차', '감사의 글'],
    'ar': ['مقدمة', 'تمهيد', 'فهرس', 'محتويات', 'شكر وتقدير'],
    'he': ['הקדמה', 'מבוא', 'פרולוג', 'תוכן', 'תודות'],
}

# Back matter keywords by language (appendix, index, glossary, bibliography, etc.)
BACKMATTER_KEYWORDS = {
    # English
    'en': ['appendix', 'appendices', 'index', 'glossary', 'bibliography', 
           'references', 'notes', 'endnotes', 'epilogue', 'afterword', 
           'colophon', 'about the author', 'biography', 'resources'],
    
    # Italian
    'it': ['appendice', 'indice analitico', 'indice dei nomi', 'glossario', 
           'bibliografia', 'riferimenti', 'note', 'epilogo', 'postfazione', 
           'colofone', 'biografia', 'risorse', 'indice'],
    
    # French
    'fr': ['annexe', 'annexes', 'index', 'glossaire', 'bibliographie', 
           'références', 'references', 'notes', 'épilogue', 'epilogue', 
           'postface', 'colophon', 'biographie', 'ressources'],
    
    # German
    'de': ['anhang', 'anhänge', 'register', 'index', 'glossar', 'literaturverzeichnis', 
           'bibliographie', 'quellenverzeichnis', 'anmerkungen', 'epilog', 
           'nachwort', 'kolophon', 'biografie', 'biographie'],
    
    # Spanish
    'es': ['apéndice', 'apendice', 'índice analítico', 'indice analitico', 
           'glosario', 'bibliografía', 'bibliografia', 'referencias', 'notas', 
           'epílogo', 'epilogo', 'postfacio', 'colofón', 'colofo', 'biografía', 
           'biografia', 'recursos'],
    
    # Portuguese
    'pt': ['apêndice', 'apendice', 'índice remissivo', 'indice remissivo', 
           'glossário', 'glossario', 'bibliografia', 'referências', 'referencias', 
           'notas', 'epílogo', 'epilogo', 'posfácio', 'posfacio', 'colofão', 
           'colofao', 'sobre o autor', 'recursos'],
    
    # Dutch
    'nl': ['bijlage', 'bijlagen', 'register', 'index', 'woordenlijst', 
           'bibliografie', 'bronnen', 'noten', 'epiloog', 'nawoord', 'colofon'],
    
    # Polish
    'pl': ['dodatek', 'załącznik', 'zalacznik', 'indeks', 'słowniczek', 
           'slowniczek', 'bibliografia', 'odniesienia', 'przypisy', 'epilog', 
           'posłowie', 'poslowie', 'kolofon'],
    
    # Russian
    'ru': ['приложение', 'указатель', 'глоссарий', 'библиография', 'ссылки', 
           'примечания', 'эпилог', 'послесловие', 'колофон', 'об авторе'],
    
    # Ukrainian
    'uk': ['додаток', 'покажчик', 'глосарій', 'бібліографія', 'посилання', 
           'примітки', 'епілог', 'післямова', 'колофон', 'про автора'],
    
    # Other languages
    'cs': ['příloha', 'rejstřík', 'glosář', 'bibliografie', 'poznámky', 'epilog', 'doslov'],
    'el': ['παράρτημα', 'ευρετήριο', 'γλωσσάρι', 'βιβλιογραφία', 'σημειώσεις', 'επίλογος'],
    'tr': ['ek', 'dizin', 'sözlük', 'kaynakça', 'notlar', 'sonsöz'],
    'sv': ['bilaga', 'bilagor', 'register', 'ordlista', 'bibliografi', 'noter', 'epilog'],
    'nb': ['vedlegg', 'register', 'ordliste', 'bibliografi', 'noter', 'epilog', 'etterord'],
    'da': ['bilag', 'register', 'ordliste', 'bibliografi', 'noter', 'epilog', 'efterord'],
    'fi': ['liite', 'liitteet', 'hakemisto', 'sanasto', 'kirjallisuus', 'loppusanat', 'epilogi'],
    'hu': ['függelék', 'tárgymutató', 'szójegyzék', 'bibliográfia', 'jegyzetek', 'epilógus', 'utószó'],
    'ro': ['anexă', 'anexa', 'index', 'glosar', 'bibliografie', 'note', 'epilog', 'postfață'],
    'ja': ['付録', '索引', '用語集', '参考文献', '注', 'エピローグ', 'あとがき'],
    'zh': ['附录', '索引', '术语表', '参考文献', '注释', '后记', '跋'],
    'ko': ['부록', '색인', '용어집', '참고문헌', '주', '에필로그', '후기'],
    'ar': ['ملحق', 'فهرس', 'معجم', 'مراجع', 'ببليوغرافيا', 'حواشي', 'خاتمة'],
    'he': ['נספח', 'מפתח', 'מילון מונחים', 'ביבליוגרפיה', 'הערות', 'אפילוג', 'אחרית דבר'],
}
# fmt: on


def get_all_chapter_keywords() -> List[str]:
    """Get all chapter keywords from all languages as a flat list (lowercase)."""
    all_keywords = []
    for lang_keywords in CHAPTER_KEYWORDS.values():
        all_keywords.extend([k.lower() for k in lang_keywords])
    return list(set(all_keywords))


def get_all_frontmatter_keywords() -> List[str]:
    """Get all frontmatter keywords from all languages as a flat list (lowercase)."""
    all_keywords = []
    for lang_keywords in FRONTMATTER_KEYWORDS.values():
        all_keywords.extend([k.lower() for k in lang_keywords])
    return list(set(all_keywords))


def get_all_backmatter_keywords() -> List[str]:
    """Get all backmatter keywords from all languages as a flat list (lowercase)."""
    all_keywords = []
    for lang_keywords in BACKMATTER_KEYWORDS.values():
        all_keywords.extend([k.lower() for k in lang_keywords])
    return list(set(all_keywords))


def detect_section_type(text: str, language: str = None) -> str:
    """
    Detect the section type from heading text.
    
    Uses multilingual keyword matching to determine if a heading indicates:
    - 'frontmatter' (preface, introduction, prologue, table of contents, etc.)
    - 'bodymatter' (chapters, parts, sections, etc.)  
    - 'backmatter' (appendix, index, glossary, bibliography, etc.)
    - 'unknown' if no match found
    
    Args:
        text: The heading text to analyze
        language: Optional language code (if None, checks all languages)
        
    Returns:
        Section type: 'frontmatter', 'bodymatter', 'backmatter', or 'unknown'
    """
    if not text:
        return 'unknown'
    
    text_lower = text.lower().strip()
    
    # Determine which keywords to use
    if language:
        lang_code = DictionaryManager.normalize_language_code(language)
        base_lang = lang_code.split('_')[0]
        
        # Get language-specific keywords, falling back to English
        frontmatter_keywords = (
            FRONTMATTER_KEYWORDS.get(lang_code) or 
            FRONTMATTER_KEYWORDS.get(base_lang) or 
            FRONTMATTER_KEYWORDS.get('en', [])
        )
        backmatter_keywords = (
            BACKMATTER_KEYWORDS.get(lang_code) or 
            BACKMATTER_KEYWORDS.get(base_lang) or 
            BACKMATTER_KEYWORDS.get('en', [])
        )
        chapter_keywords = (
            CHAPTER_KEYWORDS.get(lang_code) or 
            CHAPTER_KEYWORDS.get(base_lang) or 
            CHAPTER_KEYWORDS.get('en', [])
        )
    else:
        # Use all keywords for language-agnostic detection
        frontmatter_keywords = get_all_frontmatter_keywords()
        backmatter_keywords = get_all_backmatter_keywords()
        chapter_keywords = get_all_chapter_keywords()
    
    # Check frontmatter first (more specific patterns)
    for keyword in frontmatter_keywords:
        keyword_lower = keyword.lower()
        if text_lower.startswith(keyword_lower) or keyword_lower in text_lower:
            return 'frontmatter'
    
    # Check backmatter (specific patterns like appendix, index, glossary)
    for keyword in backmatter_keywords:
        keyword_lower = keyword.lower()
        if text_lower.startswith(keyword_lower) or keyword_lower in text_lower:
            return 'backmatter'
    
    # Check chapter/part keywords (bodymatter)
    for keyword in chapter_keywords:
        keyword_lower = keyword.lower()
        if text_lower.startswith(keyword_lower):
            return 'bodymatter'
    
    # Check for numbering patterns that indicate chapters
    # Pattern: starts with number or roman numeral followed by separator
    import re
    
    # Arabic numerals: "1.", "1 -", "1:", etc. or just "1"
    if re.match(r'^[\d]+(?:[\.\:\-–—\s]|$)', text_lower):
        return 'bodymatter'
    
    # Roman numerals: "I.", "IV -", "XII:", etc. or just "I"
    if re.match(r'^[ivxlcdm]+(?:[\.\:\-–—\s]|$)', text_lower):
        return 'bodymatter'
    
    return 'unknown'


def is_likely_heading_by_content(text: str, language: str = None) -> bool:
    """
    Check if text looks like a heading based on content patterns.
    
    This is used as a secondary check in addition to font-based detection.
    Returns True if the text matches common heading patterns.
    
    Args:
        text: The text to check
        language: Optional language code
        
    Returns:
        True if text appears to be a heading
    """
    if not text:
        return False
    
    text = text.strip()
    
    # Too long to be a heading (typical headings are < 100 chars)
    if len(text) > 200:
        return False
    
    # Empty or whitespace only
    if not text.split():
        return False
    
    # Too many words for a heading (typically < 15 words)
    word_count = len(text.split())
    if word_count > 20:
        return False
    
    # Check if it matches known heading patterns
    section_type = detect_section_type(text, language)
    if section_type != 'unknown':
        return True
    
    # Check for numbering patterns
    import re
    
    # Starts with chapter/section number patterns
    if re.match(r'^[\d]+(?:[\.\:\-–—]?\s|[\.\:\-–—]?$)', text):
        return True
    if re.match(r'^[ivxlcdm]+(?:[\.\:\-–—]?\s|[\.\:\-–—]?$)', text, re.IGNORECASE):
        return True
    
    # All caps or title case with short length is likely a heading
    if text.isupper() and len(text) < 100:
        return True
    
    return False


class DictionaryManager:
    """
    Manages spell-checking dictionaries for multiple languages.
    Provides caching and fallback mechanisms.
    """
    
    _instance = None
    _dictionaries: Dict[str, any] = {}
    _available_languages: Optional[List[str]] = None
    _enchant_available: Optional[bool] = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    @classmethod
    def is_enchant_available(cls) -> bool:
        """Check if pyenchant is available."""
        if cls._enchant_available is None:
            try:
                import enchant
                cls._enchant_available = True
            except ImportError:
                cls._enchant_available = False
        return cls._enchant_available
    
    @classmethod
    def get_available_languages(cls) -> List[str]:
        """Get list of available language dictionaries."""
        if cls._available_languages is None:
            if cls.is_enchant_available():
                try:
                    import enchant
                    cls._available_languages = enchant.list_languages()
                except Exception:
                    cls._available_languages = []
            else:
                cls._available_languages = []
        return cls._available_languages
    
    @classmethod
    def get_dictionary(cls, language: str = 'en_US'):
        """
        Get a dictionary for the specified language.
        
        Args:
            language: Language code (e.g., 'en_US', 'fr_FR', 'de_DE')
            
        Returns:
            Enchant dictionary object or None if not available
        """
        if not cls.is_enchant_available():
            return None
        
        # Normalize language code
        lang_code = cls.normalize_language_code(language)
        
        # Check cache
        if lang_code in cls._dictionaries:
            return cls._dictionaries[lang_code]
        
        try:
            import enchant
            
            # Try the exact code first
            if enchant.dict_exists(lang_code):
                dictionary = enchant.Dict(lang_code)
                cls._dictionaries[lang_code] = dictionary
                return dictionary
            
            # Try base language code (e.g., 'en' from 'en_US')
            base_lang = lang_code.split('_')[0]
            if base_lang != lang_code and enchant.dict_exists(base_lang):
                dictionary = enchant.Dict(base_lang)
                cls._dictionaries[lang_code] = dictionary
                return dictionary
            
            # Dictionary not available
            print(f"[WARN] Dictionary for '{lang_code}' not available")
            cls._dictionaries[lang_code] = None
            return None
            
        except Exception as e:
            print(f"[WARN] Could not load dictionary for '{lang_code}': {e}")
            cls._dictionaries[lang_code] = None
            return None
    
    @classmethod
    def normalize_language_code(cls, language: str) -> str:
        """
        Normalize a language name/code to enchant format.
        
        Args:
            language: Language name or code (case-insensitive)
            
        Returns:
            Normalized language code (e.g., 'en_US')
        """
        if not language:
            return 'en_US'
        
        lang_lower = language.lower().strip()
        
        # Check if it's in our mapping
        if lang_lower in LANGUAGE_CODES:
            return LANGUAGE_CODES[lang_lower]
        
        # If it looks like a valid code (e.g., 'en_AU'), return it normalized
        if '_' in language:
            parts = language.split('_')
            return f"{parts[0].lower()}_{parts[1].upper()}"
        
        # Return as-is for unknown languages
        return language
    
    @classmethod
    def is_non_hyphenating_language(cls, language: str) -> bool:
        """
        Check if a language typically doesn't use hyphenation for word breaks.
        
        Args:
            language: Language code
            
        Returns:
            True if the language doesn't use hyphen word breaks
        """
        lang_code = cls.normalize_language_code(language)
        base_lang = lang_code.split('_')[0]
        return lang_code in NON_HYPHENATING_LANGUAGES or base_lang in NON_HYPHENATING_LANGUAGES
    
    @classmethod
    def get_compound_prefixes(cls, language: str) -> List[str]:
        """
        Get common compound word prefixes for a language.
        
        Args:
            language: Language code
            
        Returns:
            List of common compound prefixes
        """
        lang_code = cls.normalize_language_code(language)
        base_lang = lang_code.split('_')[0]
        
        # Check for exact match first
        if lang_code in COMPOUND_PREFIXES:
            return COMPOUND_PREFIXES[lang_code]
        
        # Check base language
        if base_lang in COMPOUND_PREFIXES:
            return COMPOUND_PREFIXES[base_lang]
        
        # Default to English prefixes as fallback
        return COMPOUND_PREFIXES.get('en', [])


def is_valid_word(word: str, language: str = 'en_US') -> Optional[bool]:
    """
    Check if a word is valid using the language dictionary.
    
    Args:
        word: Word to check
        language: Language code (default: 'en_US')
        
    Returns:
        True if word is valid, False if invalid, None if dictionary not available
    """
    if not word:
        return False
    
    dictionary = DictionaryManager.get_dictionary(language)
    
    if dictionary is None:
        # Dictionary not available - return None to indicate "unknown"
        return None
    
    try:
        # Check if word is in dictionary (case-insensitive)
        return (dictionary.check(word) or 
                dictionary.check(word.lower()) or 
                dictionary.check(word.capitalize()))
    except Exception:
        return None


def should_dehyphenate(word_before_hyphen: str, word_after_hyphen: str, 
                       language: str = 'en_US') -> bool:
    """
    Determine if a hyphen should be removed based on context and language.
    
    Strategy:
    1. For non-hyphenating languages (Chinese, Japanese, etc.), never dehyphenate
    2. If dictionary is available:
       - If combined word is valid and hyphenated is not → remove hyphen
       - If both are valid → keep hyphen (compound word)
       - If neither is valid but word_before is incomplete → remove hyphen
    3. If dictionary is not available (fallback heuristics):
       - If word_before looks incomplete (not a standalone word) → remove hyphen
       - If word_after starts with lowercase → remove hyphen
       - Common compound word patterns → keep hyphen
    
    Args:
        word_before_hyphen: The word part before the hyphen (e.g., "instruc")
        word_after_hyphen: The word part after the hyphen (e.g., "tions")
        language: Language code for dictionary lookup
        
    Returns:
        True if hyphen should be removed (line-break hyphen)
        False if hyphen should be kept (legitimate compound word)
    """
    # Clean up the words
    word_before = word_before_hyphen.strip()
    word_after = word_after_hyphen.strip()
    
    if not word_before or not word_after:
        return False
    
    # For non-hyphenating languages, never dehyphenate
    if DictionaryManager.is_non_hyphenating_language(language):
        return False
    
    # Get the first word from word_after (in case it's a full sentence)
    first_word_after = word_after.split()[0] if word_after.split() else word_after
    
    # Combine the words
    combined = word_before + first_word_after
    hyphenated = word_before + '-' + first_word_after
    
    # Try dictionary-based approach first
    word_before_valid = is_valid_word(word_before, language)
    combined_valid = is_valid_word(combined, language)
    hyphenated_valid = is_valid_word(hyphenated, language)
    
    # If dictionary is available (not None)
    if word_before_valid is not None:
        # Dictionary-based logic
        
        # If word_before is not valid (incomplete word fragment), likely a line break
        if not word_before_valid:
            # Check if it's a known compound prefix
            compound_prefixes = DictionaryManager.get_compound_prefixes(language)
            if word_before.lower() in compound_prefixes:
                 return False  # Keep hyphen (e.g. "co-", "anti-")
            
            # Additional check: if word_before is very short (1-2 chars) and capitalized, it might be an initial?
            # But initials usually have periods. "A-Team". "A" is valid.
            
            return True  # Remove hyphen - assume fragment

        
        # If combined word is valid and hyphenated version is not, remove hyphen
        if combined_valid and not hyphenated_valid:
            return True  # Remove hyphen
        
        # If both are valid, keep hyphen (compound word like "well-known")
        if combined_valid and hyphenated_valid:
            return False  # Keep hyphen
        
        # If neither is valid, use heuristics
        if not combined_valid and not hyphenated_valid:
            # Check if word_after starts with lowercase (continuation)
            if first_word_after and first_word_after[0].islower():
                return True  # Remove hyphen
            # Default to removing for unknown words
            return True
    
    # Fallback: Heuristic-based approach (when dictionary is not available)
    
    # Get compound prefixes for this language
    compound_prefixes = DictionaryManager.get_compound_prefixes(language)
    
    # Common compound suffixes (mostly language-agnostic)
    common_compound_suffixes = ['known', 'aware', 'made', 'being', 'sufficient', 
                                 'president', 'wife', 'husband', 'founder', 'worker', 
                                 'level', 'range', 'final', 'annual', 'monthly', 
                                 'weekly', 'daily', 'term', 'time', 'year', 'old', 
                                 'new', 'virus', 'bacterial', 'social']
    
    word_before_lower = word_before.lower()
    first_word_after_lower = first_word_after.lower()
    
    # Check if this matches common compound word patterns
    if word_before_lower in compound_prefixes and first_word_after_lower in common_compound_suffixes:
        return False  # Keep hyphen - likely a compound word
    
    # Special case: "state-of-the-art" type patterns
    phrase_connectors = ['of', 'to', 'the', 'and', 'or', 'in', 'on', 'for', 'by', 'with']
    if word_before_lower in ['state', 'out', 'up', 'down', 'in', 'off', 'on'] and first_word_after_lower in phrase_connectors:
        return False  # Keep hyphen - likely a compound phrase
    
    # Heuristic 2: If word_after starts with lowercase, it's likely a continuation
    # This is a very strong signal for most languages
    if first_word_after and first_word_after[0].islower():
        return True  # Remove hyphen
        
    # Heuristic 3: Check if word_before looks like an incomplete word fragment
    incomplete_endings = ['tion', 'sion', 'ment', 'ness', 'ing', 'ed', 'er', 'est', 
                          'ly', 'ful', 'less', 'able', 'ible', 'ive', 'al', 'ic']
    
    combined_lower = combined.lower()
    for ending in incomplete_endings:
        if combined_lower.endswith(ending) and not word_before_lower.endswith(ending):
            return True  # Remove hyphen - word_before is incomplete
    
    # Heuristic 4: If word_before is very short (1-2 chars) and not a common prefix
    if len(word_before) <= 2 and word_before_lower not in compound_prefixes:
        # Loophole: if it's a number? "1-2"
        if word_before.isdigit():
             return False # Keep hyphen (range)
             
        if first_word_after and first_word_after[0].isupper():
            return False  # Keep hyphen (e.g. "A-Team", "X-Ray")
    
    # Heuristic 5: Check for vowel patterns (Script dependent, mostly for Latin/Cyrillic/Greek)
    vowels = set('aeiouyàáâãäåæçèéêëìíîïðñòóôõöøùúûüýÿąćęłńóśźżăâîșțäöüßаеёиоуыэюя')
    word_before_has_vowel = any(c.lower() in vowels for c in word_before)
    
    if not word_before_has_vowel and len(word_before) > 1 and word_before.isalpha():
        return True  # Remove hyphen (consonant clutter likely fragment)
    
    # Default: Remove hyphen (assume line break) - "100% reliable" preference
    return True


def _strip_html_tags(text: str) -> str:
    """
    Strip all HTML tags from text, returning only the text content.
    
    Args:
        text: Text potentially containing HTML tags
        
    Returns:
        Text with all HTML tags removed
    """
    import re
    return re.sub(r'<[^>]+>', '', text)


def _extract_text_and_trailing_tags(text: str) -> Tuple[str, str]:
    """
    Separate text content from trailing HTML closing tags.
    
    For example: "impu-</em>" -> ("impu-", "</em>")
                 "word</strong></em>" -> ("word", "</strong></em>")
    
    Args:
        text: Text potentially ending with HTML closing tags
        
    Returns:
        Tuple of (text_content, trailing_tags)
    """
    import re
    # Match trailing closing tags like </em>, </strong>, </sup>, etc.
    match = re.search(r'^(.*?)((?:</[a-zA-Z]+>)+)$', text)
    if match:
        return match.group(1), match.group(2)
    return text, ''


def _extract_leading_tags_and_text(text: str) -> Tuple[str, str]:
    """
    Separate leading HTML opening tags from text content.
    
    For example: "<em>gnando" -> ("<em>", "gnando")
                 "<strong><em>word" -> ("<strong><em>", "word")
    
    Args:
        text: Text potentially starting with HTML opening tags
        
    Returns:
        Tuple of (leading_tags, text_content)
    """
    import re
    # Match leading opening tags like <em>, <strong>, <sup>, etc.
    match = re.search(r'^((?:<[a-zA-Z]+>)+)(.*)$', text)
    if match:
        return match.group(1), match.group(2)
    return '', text


def _ends_with_hyphen(text: str) -> Tuple[bool, str, str]:
    """
    Check if text ends with a hyphen, accounting for HTML tags.
    
    Handles complex cases like:
    - "impu-</em>" -> (True, "impu-", "</em>")
    - "word</em>" -> (False, "word</em>", "")
    - "impu-" -> (True, "impu-", "")
    - "<em>impu</em><em>-</em>" -> (True, "<em>impu</em><em>-", "</em>")
    
    Args:
        text: Text to check (may contain HTML tags)
        
    Returns:
        Tuple of (ends_with_hyphen, text_content, trailing_tags)
    """
    stripped_text = text.rstrip()
    
    # First, check if the pure text (with HTML stripped) ends with a hyphen
    pure_text = _strip_html_tags(stripped_text)
    
    ends_with_hyph = False
    for hyphen in HYPHENS:
        if pure_text.endswith(hyphen):
            ends_with_hyph = True
            break
    
    if not ends_with_hyph:
        # No hyphen in pure text
        return False, stripped_text, ''
    
    # Find where the hyphen is in the original text (accounting for HTML)
    # We need to extract trailing tags after the hyphen
    text_content, trailing_tags = _extract_text_and_trailing_tags(stripped_text)
    
    # Check if text_content (after removing trailing tags) ends with hyphen
    for hyphen in HYPHENS:
        if text_content.endswith(hyphen):
            return True, text_content, trailing_tags
    
    # The hyphen might be inside the trailing tags (e.g., "<em>-</em>")
    # In this case, we need to find a more complex split point
    import re
    
    # Look for pattern: (content)(hyphen)(closing_tags)
    # or: (content)(opening+hyphen+closing)(more_closing)
    for hyphen in HYPHENS:
        # Pattern: text-</tag> or text</tag1><tag2>-</tag2>
        # We want to find the hyphen and split after it
        
        # Find the last hyphen in the string (considering it might be within tags)
        last_hyphen_idx = stripped_text.rfind(hyphen)
        if last_hyphen_idx >= 0:
            # Check if this hyphen is the last non-tag character
            after_hyphen = stripped_text[last_hyphen_idx + 1:]
            # Should only be closing tags after the hyphen
            if re.match(r'^(</[a-zA-Z]+>)*$', after_hyphen.strip()):
                return True, stripped_text[:last_hyphen_idx + 1], after_hyphen
    
    # Fallback - just return with hyphen acknowledged but no tag split
    return True, stripped_text, ''


def _starts_with_letter(text: str) -> Tuple[bool, str, str]:
    """
    Check if text starts with a letter, accounting for HTML tags.
    
    For example: "<em>gnando" -> (True, "<em>", "gnando")
                 "gnando" -> (True, "", "gnando")
                 "<em>123" -> (False, "<em>", "123")
    
    Args:
        text: Text to check (may contain HTML tags)
        
    Returns:
        Tuple of (starts_with_letter, leading_tags, text_after_tags)
    """
    leading_tags, text_content = _extract_leading_tags_and_text(text.lstrip())
    
    if text_content and text_content[0].isalpha():
        return True, leading_tags, text_content
    
    return False, leading_tags, text_content


def dehyphenate_text(text_parts: List[str], language: str = 'en_US') -> str:
    """
    Join text parts while intelligently removing hyphens that split words across lines.
    
    Uses dictionary-based validation to distinguish between:
    - Line-break hyphens: "instruc-tions" → "instructions"
    - Legitimate compound words: "well-known" → "well-known"
    
    Now HTML-aware: properly handles text wrapped in HTML tags like <em>, <strong>, etc.
    For example: "<em>impu-</em>" + "<em>gnando</em>" → "<em>impugnando</em>"
    
    Args:
        text_parts: List of text strings from different lines (may contain HTML tags)
        language: Language code for dictionary lookup
        
    Returns:
        Joined text with intelligent dehyphenation applied
    """
    if not text_parts:
        return ""
    
    if len(text_parts) == 1:
        return text_parts[0].strip()
    
    # For non-hyphenating languages, just join without processing
    if DictionaryManager.is_non_hyphenating_language(language):
        return ' '.join(part.strip() for part in text_parts)
    
    # Process line by line, joining hyphenated words
    result = []
    i = 0
    
    while i < len(text_parts):
        part = text_parts[i].rstrip()
        
        # Check if this part ends with a hyphen (HTML-aware) and there's a next part
        has_hyphen, text_content, trailing_tags = _ends_with_hyphen(part)
        
        if has_hyphen and i < len(text_parts) - 1:
            next_part = text_parts[i + 1].lstrip()
            
            # Check if next part starts with a letter (HTML-aware)
            starts_letter, leading_tags, next_text_content = _starts_with_letter(next_part)
            
            if starts_letter and next_text_content:
                # Strip HTML tags to get pure text for word extraction
                pure_text_before = _strip_html_tags(text_content[:-1])  # Remove hyphen for analysis
                pure_text_after = _strip_html_tags(next_text_content)
                
                # Extract the word before the hyphen (from pure text)
                words_before = pure_text_before.split()
                if words_before:
                    word_before_hyphen = words_before[-1]
                    
                    # Extract the word after the hyphen (from pure text)
                    words_after = pure_text_after.split()
                    word_after_hyphen = words_after[0] if words_after else pure_text_after
                    
                    # Decide whether to remove hyphen based on pure text
                    if should_dehyphenate(word_before_hyphen, word_after_hyphen, language):
                        # Remove hyphen - it's a line break
                        # For HTML-aware merging, we need to handle the tags properly
                        
                        # Remove the hyphen from text_content (which may have HTML)
                        # The hyphen is at the end of text_content
                        text_without_hyphen = text_content[:-1]
                        
                        # Combine: text_without_hyphen + trailing_tags (from first part) 
                        #          + next content with its tags
                        # But we want to merge the WORDS, not just concatenate
                        
                        # Get the prefix (everything except the last word) from original part
                        # We need to work with HTML-stripped text for word boundaries
                        prefix_words = _strip_html_tags(text_without_hyphen).split()[:-1] if words_before else []
                        
                        # Build the combined word from the pure text
                        combined_word = word_before_hyphen + word_after_hyphen
                        
                        # Get suffix (everything except first word) from next part pure text
                        suffix_words = words_after[1:] if len(words_after) > 1 else []
                        suffix = ' '.join(suffix_words)
                        
                        # Now reconstruct with HTML - we need to be smart about tag preservation
                        # Strategy: For Italian text like "<em>impu-</em>" + "<em>gnando</em>"
                        # We want the result to be "<em>impugnando</em>" if both have same tags
                        
                        # Simple approach: 
                        # 1. Take text_without_hyphen (has opening tags but no closing)
                        # 2. Add the continuation word directly
                        # 3. Use trailing tags from next_text_content only
                        
                        # Find where the last word starts in text_without_hyphen
                        last_word_pos = text_without_hyphen.rfind(word_before_hyphen)
                        if last_word_pos >= 0:
                            prefix_with_tags = text_without_hyphen[:last_word_pos]
                            word_before_with_tags = text_without_hyphen[last_word_pos:]
                        else:
                            prefix_with_tags = ''
                            word_before_with_tags = text_without_hyphen
                        
                        # For next_text_content, find where the first word ends
                        # next_text_content could be "gnando</em>" or just "gnando la penna"
                        # We need to find the word boundary
                        
                        # Split on whitespace but preserve the rest
                        first_word_match = next_text_content.split(None, 1)  # Split on first whitespace
                        if first_word_match:
                            # The first element is the first word (may include closing tags like "gnando</em>")
                            word_after_with_rest = first_word_match[0]  # e.g., "gnando</em>" or "gnando"
                            rest_after_first = first_word_match[1] if len(first_word_match) > 1 else ''
                        else:
                            word_after_with_rest = next_text_content
                            rest_after_first = ''
                        
                        # Build the combined word - just merge the word parts
                        # word_before_with_tags contains any opening tags and the first part of the word
                        # word_after_with_rest contains the second part and any closing tags
                        combined_content = word_before_with_tags + word_after_with_rest
                        
                        # Build the final result
                        if prefix_with_tags.strip():
                            current_result = prefix_with_tags + combined_content
                        else:
                            current_result = combined_content
                        
                        # Handle suffix/rest from next part
                        if rest_after_first:
                            current_result = current_result + ' ' + rest_after_first
                        
                        # Check if the combined result ends with a hyphen (consecutive hyphenation)
                        consecutive_hyphen, _, _ = _ends_with_hyphen(current_result)
                        if consecutive_hyphen:
                            # Consecutive hyphenation - push merged result for re-processing
                            # current_result already contains all text from both parts
                            # (via rest_after_first), so do NOT append suffix again
                            text_parts[i + 1] = current_result
                            i += 1
                            continue
                        else:
                            result.append(current_result)
                    else:
                        # Keep hyphen - it's a compound word
                        # Merge word parts without space: "well-" + "known rest" → "well-known rest"
                        next_words = next_text_content.split(None, 1)
                        first_word_after = next_words[0] if next_words else ""
                        rest_after = next_words[1] if len(next_words) > 1 else ""
                        
                        # Join: current part (with hyphen) + leading tags + first word (no space)
                        merged = text_content + trailing_tags + leading_tags + first_word_after
                        if rest_after:
                            merged += ' ' + rest_after
                        result.append(merged)
                        i += 2  # Skip both parts since we consumed the next one
                        continue
                    
                    i += 2  # Skip the next part since we've already processed it
                    continue
                else:
                    # No words before hyphen, just remove hyphen and join
                    result.append(text_content[:-1] + trailing_tags + next_part)
                    i += 2
                    continue
            else:
                # Hyphen at end but next part doesn't start with letter
                result.append(part)
        else:
            # No hyphen at end, just add the part
            result.append(part)
        
        i += 1
    
    # Join all parts with spaces
    return ' '.join(result).strip()


def get_supported_languages() -> Dict[str, str]:
    """
    Get a dictionary of supported languages with their display names.
    
    Returns:
        Dictionary mapping language codes to display names
    """
    # Base list of languages with display names
    languages = {
        'en_US': 'English (US)',
        'en_GB': 'English (UK)',
        'es': 'Spanish',
        'es_ES': 'Spanish (Spain)',
        'es_MX': 'Spanish (Mexico)',
        'fr': 'French',
        'fr_FR': 'French (France)',
        'fr_CA': 'French (Canada)',
        'de': 'German',
        'de_DE': 'German (Germany)',
        'de_AT': 'German (Austria)',
        'it': 'Italian',
        'it_IT': 'Italian (Italy)',
        'pt': 'Portuguese',
        'pt_PT': 'Portuguese (Portugal)',
        'pt_BR': 'Portuguese (Brazil)',
        'nl': 'Dutch',
        'pl': 'Polish',
        'ru': 'Russian',
        'uk': 'Ukrainian',
        'cs': 'Czech',
        'el': 'Greek',
        'tr': 'Turkish',
        'ar': 'Arabic',
        'he': 'Hebrew',
        'hi': 'Hindi',
        'zh': 'Chinese',
        'ja': 'Japanese',
        'ko': 'Korean',
        'sv': 'Swedish',
        'nb': 'Norwegian',
        'da': 'Danish',
        'fi': 'Finnish',
        'hu': 'Hungarian',
        'ro': 'Romanian',
        'bg': 'Bulgarian',
        'af': 'Afrikaans',
        'id': 'Indonesian',
        'vi': 'Vietnamese',
        'th': 'Thai',
    }
    
    # Check which ones are actually available
    available = DictionaryManager.get_available_languages()
    
    result = {}
    for code, name in languages.items():
        base_code = code.split('_')[0]
        # Include if exact match or base language is available
        if code in available or base_code in available:
            result[code] = f"{name} ✓"
        else:
            result[code] = f"{name} (heuristics only)"
    
    return result
