"""Grade-one composition units. Never rewrite the stored text."""
import re
import unicodedata

# Initial + final spellings. Limit unmarked syllables to avoid matching English.
_GROUPS = {
    '': 'a ai an ang ao e ei en eng er o ou ê m n ng',
    'b': 'a ai an ang ao ei en eng i ian iao ie in ing o u',
    'p': 'a ai an ang ao ei en eng i ian iao ie in ing o ou u',
    'm': 'a ai an ang ao e ei en eng i ian iao ie in ing iu o ou u',
    'f': 'a an ang ei en eng o ou u',
    'd': 'a ai an ang ao e ei en eng i ia ian iao ie ing iu ong ou u uan ui un uo',
    't': 'a ai an ang ao e ei eng i ian iao ie ing ong ou u uan ui un uo',
    'n': 'a ai an ang ao e ei en eng i ian iang iao ie in ing iu ong ou u uan uo ü üe',
    'l': 'a ai an ang ao e ei eng i ia ian iang iao ie in ing iu o ong ou u uan un uo ü üe',
    'g k h': 'a ai an ang ao e ei en eng ong ou u ua uai uan uang ui un uo',
    'j q x': 'i ia ian iang iao ie in ing iong iu u uan ue un',
    'zh ch sh': 'a ai an ang ao e ei en eng i ong ou u ua uai uan uang ui un uo',
    'r': 'an ang ao e en eng i ong ou u uan ui un uo',
    'z c s': 'a ai an ang ao e ei en eng i ong ou u uan ui un uo',
    'y': 'a an ang ao e i in ing o ong ou u uan ue un',
    'w': 'a ai an ang ei en eng o u',
}
_VALID={i+f for initials,finals in _GROUPS.items()
        for i in initials.split(' ') for f in finals.split()}-{'shong'}
_TONES='āáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜńňǹḿ'
_BASE=str.maketrans(_TONES,'aaaaeeeeiiiioooouuuuüüüünnnm')
_RUN=re.compile('([a-züê'+_TONES+r'\u0300-\u030c]+)|.',re.I|re.S)


def syllables(run):
    # NFC only on the rendering/counting copy (including decomposed tone marks).
    text=unicodedata.normalize('NFC',run)
    lower=text.lower()
    plain=lower.translate(_BASE)
    marked=lower!=plain
    if not marked:
        return [text] if plain in _VALID and text.islower() else []
    # Prefer fewest units, then longest first. Never combine two marked vowels.
    # Work backwards so e.g. diànyǐng and péngyou both keep their boundaries.
    best={len(text):(0,None)}
    for i in range(len(text)-1,-1,-1):
        for j in range(min(i+6,len(text)),i,-1):
            if j not in best or plain[i:j] not in _VALID:
                continue
            if sum(c in _TONES for c in lower[i:j])>1:
                continue
            cost=best[j][0]+1
            if i not in best or cost<best[i][0]:
                best[i]=(cost,j)
    if 0 not in best:
        return []
    parts=[]
    i=0
    while i<len(text):
        j=best[i][1]
        parts.append(text[i:j])
        i=j
    return parts


def units(text):
    """Yield visible strings and their contribution to the ordinary character count."""
    for match in _RUN.finditer(text):
        run=match[0]
        if run.isspace():
            continue
        parts=syllables(run) if match.lastindex else []
        if parts:
            for part in parts:
                yield part,1
        else:
            yield run,len(run)
