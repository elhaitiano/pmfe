"""Local, printer-independent PDF rendering of the filled Dashboard worksheet."""
from io import BytesIO
from pathlib import Path
from html import escape
from decimal import Decimal
import math,sys,re,os
from xml.etree import ElementTree as ET
from openpyxl import load_workbook

def colour(value,theme,default='transparent'):
    if value is None:return default
    if value.type=='rgb':return '#'+value.rgb[-6:]
    if value.type=='theme':
        base=theme[value.theme] if value.theme<len(theme) else '000000'
        tint=value.tint or 0;rgb=[int(base[i:i+2],16) for i in [0,2,4]]
        return '#'+''.join(f'{int(x*(1+tint) if tint<0 else x+(255-x)*tint):02x}' for x in rgb)
    if value.type=='indexed':
        from openpyxl.styles.colors import COLOR_INDEXED
        return '#'+COLOR_INDEXED[value.indexed][-6:] if value.indexed<len(COLOR_INDEXED) else default
    return default

def display(value,fmt):
    if value is None:return ''
    if not isinstance(value,(int,float,Decimal)):return str(value)
    from django.template.defaultfilters import floatformat
    if '%' in fmt:
        places=len(fmt.split('.')[1].split('%')[0]) if '.' in fmt else 0
        return str(floatformat(Decimal(str(value))*100,f'{places}u')).replace('.',',')+'%'
    if '.' in fmt and '0' in fmt:return str(floatformat(Decimal(str(value)),f'{len(fmt.split(".")[1])}u')).replace('.',',')
    return str(int(value)) if value==int(value) else str(value).replace('.',',')

def html(raw):
    book=load_workbook(BytesIO(raw),data_only=True);sheet=book['Dashboard']
    theme=[]
    if book.loaded_theme:
        root=ET.fromstring(book.loaded_theme);scheme=root.find('.//{http://schemas.openxmlformats.org/drawingml/2006/main}clrScheme')
        for child in scheme:
            c=next(iter(child));theme.append(c.attrib.get('lastClr',c.attrib.get('val','000000')))
        # Excel's indexed theme order differs from clrScheme element order.
        if len(theme)>=4:theme[:4]=[theme[1],theme[0],theme[3],theme[2]]
    def width(col):
        for dim in sheet.column_dimensions.values():
            if (dim.min or 0)<=col<=(dim.max or 0):return int((dim.width or 8.43)*7+5)
        return int((sheet.sheet_format.defaultColWidth or 8.43)*7+5)
    cols={c:width(c) for c in range(2,19)};xs={2:0}
    for c in range(3,20):xs[c]=xs[c-1]+cols[c-1]
    area=re.search(r'\$R\$(\d+)',str(sheet.print_area));last=int(area.group(1)) if area else sheet.max_row
    heights={r:(sheet.row_dimensions[r].height or sheet.sheet_format.defaultRowHeight or 15)*4/3 for r in range(2,last+1)}
    total_width=sum(cols.values());scale=min(1,733/total_width)
    one_page=min(scale,1055/sum(heights.values()))
    if one_page>=.8:scale=one_page
    capacity=1055/scale
    merges={};covered=set()
    for m in sheet.merged_cells.ranges:
        merges[(m.min_row,m.min_col)]=m
        covered.update((r,c) for r in range(m.min_row,m.max_row+1) for c in range(m.min_col,m.max_col+1) if (r,c)!=(m.min_row,m.min_col))
    qheader=next((r for r in range(2,sheet.max_row+1) if sheet.cell(r,2).value=='Pergunta'),None)
    rows=list(range(2,last+1));pages=[];current=[];height=0
    while rows:
        r=rows.pop(0);h=heights[r]
        # Never cut the official two-row merged block or a question row.
        for (mr,_),m in merges.items():
            if mr==r and m.max_row>r:h=max(h,sum(heights.get(n,20) for n in range(r,m.max_row+1)))
        if current and height+h>capacity+.5:
            pages.append(current);current=[];height=0
            if qheader and r>qheader:
                current=[2,3,7,qheader];height=sum(heights[n] for n in current)
        current.append(r);height+=heights[r]
    if current:pages.append(current)
    output=[]
    for page_rows in pages:
        ys={};y=0
        for r in page_rows:ys[r]=y;y+=heights[r]
        cells=[]
        for r in page_rows:
            for c in range(2,19):
                if (r,c) in covered:continue
                cell=sheet.cell(r,c);merged=merges.get((r,c));last_col=merged.max_col if merged else c
                last_row=merged.max_row if merged else r
                w=sum(cols.get(n,0) for n in range(c,last_col+1));h=sum(heights.get(n,0) for n in range(r,last_row+1))
                font=cell.font;a=cell.alignment;fill=colour(cell.fill.fgColor,theme,'white') if cell.fill.patternType=='solid' else 'white'
                family="'Consolas','Liberation Mono',monospace" if font.name=='Consolas' else f"'{escape(font.name or 'Calibri')}',Calibri,Carlito,Arial,'Liberation Sans',sans-serif"
                style=f"left:{xs[c]*scale}px;top:{ys[r]*scale}px;width:{w*scale}px;height:{h*scale}px;padding:0 {4*scale}px;background:{fill};color:{colour(font.color,theme,'#000000')};font-family:{family};font-size:{(font.sz or 11)*4/3*scale}px;font-weight:{700 if font.bold else 400};font-style:{'italic' if font.italic else 'normal'};"
                style+=f'text-align:{a.horizontal if a.horizontal in ["left","center","right"] else "right" if isinstance(cell.value,(int,float)) else "left"};align-items:{"center" if a.vertical=="center" else "flex-end" if a.vertical=="bottom" else "flex-start"};'
                for edge in ['left','right','top','bottom']:
                    border=getattr(cell.border,edge)
                    if border and border.style:style+=f'border-{edge}:1px solid {colour(border.color,theme,"#dce4ed")};'
                text=escape(display(cell.value,cell.number_format));wrap='normal' if a.wrap_text else 'nowrap'
                cells.append(f'<div class="cell" style="{style}"><span style="white-space:{wrap}">{text}</span></div>')
        output.append(f'<section class="page" style="height:{math.ceil(y*scale)}px"><div class="sheet" style="left:{(733-total_width*scale)/2}px;width:{total_width*scale}px;height:{y*scale}px">'+''.join(cells)+'</div></section>')
    return '<!doctype html><html lang="pt"><meta charset="utf-8"><style>@page{size:A4 portrait;margin:8mm}*{box-sizing:border-box}body{margin:0;background:white}.page{position:relative;page-break-after:always;break-inside:avoid;width:733px}.page:last-child{page-break-after:auto}.sheet{position:absolute;top:0;left:0}.cell{font-variant-ligatures:none;font-feature-settings:"liga" 0,"clig" 0;position:absolute;display:flex;padding:0 4px;overflow:hidden}.cell span{display:block;width:100%;line-height:1.15;overflow-wrap:break-word}</style><body>'+''.join(output)+'</body></html>'

def render(raw):
    try:from playwright.sync_api import sync_playwright
    except ImportError:
        for parent in Path(__file__).resolve().parents:
            packages=parent/'.venv/Lib/site-packages'
            if (packages/'playwright').is_dir():
                if str(packages) not in sys.path:sys.path.append(str(packages))
                break
        from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        channel=os.environ.get('PMF_PDF_BROWSER_CHANNEL','msedge' if sys.platform=='win32' else '')
        options={'headless':True}
        if channel:options['channel']=channel
        browser=pw.chromium.launch(**options)
        try:
            page=browser.new_page();page.set_content(html(raw),wait_until='load');page.evaluate('document.fonts.ready')
            return page.pdf(format='A4',print_background=True,prefer_css_page_size=True,display_header_footer=False)
        finally:browser.close()
