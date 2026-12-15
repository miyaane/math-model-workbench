"""Audit Latin/digit fonts, proving any simple-font mathematical glyph aliases."""
from pathlib import Path
import argparse,hashlib,io,json,re
import pymupdf

MATH_GLYPHS={'summationtext','summationdisplay','producttext','productdisplay','coproducttext','coproductdisplay','tildewide','tildewider','tildewidest','hatwide','hatwider','hatwidest','integraltext','integraldisplay','uniontext','uniondisplay','intersectiontext','intersectiondisplay'}

def audit(path):
    doc=pymupdf.open(path);raw=[];resolved=[];violations=[];cache={}
    for i,page in enumerate(doc):
        for block in page.get_text('dict')['blocks']:
            for line in block.get('lines',[]):
                for span in line['spans']:
                    if not re.search('[A-Za-z0-9]',span['text']) or 'TimesNewRoman' in span['font']:continue
                    hit={'page':i+1,'font':span['font'],'text':span['text']};raw.append(hit);proof=None
                    for xref,ext,subtype,base,*_ in page.get_fonts(full=True):
                        if base.split('+')[-1]!=span['font'] or subtype!='Type1' or ext!='cff':continue
                        # PDF overrides would require a different encoding decoder.
                        if doc.xref_get_key(xref,'Encoding')[0]!='null':continue
                        if xref not in cache:
                            try:
                                from fontTools.cffLib import CFFFontSet
                                cff=CFFFontSet();cff.decompile(io.BytesIO(doc.extract_font(xref)[3]),None);top=cff[cff.fontNames[0]];enc=top.Encoding;cache[xref]=enc if isinstance(enc,list) else None
                            except (ImportError,ValueError,AttributeError,IndexError):cache[xref]=None
                        encoding=cache[xref]
                        if encoding is None:continue
                        chars=[ch for ch in span['text'] if re.search('[A-Za-z0-9]',ch)];names=[encoding[ord(ch)] if ord(ch)<len(encoding) else None for ch in chars]
                        if names and all(n in MATH_GLYPHS for n in names):proof={'font_xref':xref,'encoding_source':'Embedded CFF encoding, no PDF override','aliases':[{'extracted_character':ch,'actual_glyph_name':name} for ch,name in zip(chars,names)]};break
                    if proof:resolved.append({**hit,'proof':proof})
                    else:violations.append(hit)
    return {'pdf':str(Path(path).resolve()),'pdf_sha256':hashlib.sha256(Path(path).read_bytes()).hexdigest(),'pages':len(doc),'raw_nonTNR_ascii_hits':raw,'verified_mathematical_symbol_aliases':resolved,'unresolved_Latin_or_digit_font_violations':violations,'scope':'Latin/digit span-font audit with embedded simple-font glyph-name proof. CFF symbol aliases are not Latin letters; no general exemption for non-TNR math letters or numbers. Visual inspection, boldness and document compliance remain separate.','passed':not violations}

def main():
    p=argparse.ArgumentParser();p.add_argument('pdf');p.add_argument('--output',required=True);a=p.parse_args();v=audit(a.pdf);Path(a.output).write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'pages':v['pages'],'raw_flags':len(v['raw_nonTNR_ascii_hits']),'proved_symbols':len(v['verified_mathematical_symbol_aliases']),'unresolved':len(v['unresolved_Latin_or_digit_font_violations']),'passed':v['passed']}));raise SystemExit(0 if v['passed'] else 1)
if __name__=='__main__':main()
