"""Presentation-only V2 exports. All numerical indicators come from PMFE summaries.

The workbook is always opened from the immutable model. Formulae only select
already computed scope values or draw bars. PDF is rendered from its Dashboard.
"""
from copy import copy
from io import BytesIO
from pathlib import Path
from decimal import Decimal
import json,math,re,sys,zipfile,os
from xml.etree import ElementTree as ET
from html import escape
from openpyxl import load_workbook
from openpyxl.cell.cell import MergedCell
from openpyxl.styles import Alignment,Font
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.workbook.properties import CalcProperties
from .direct_assessments import excel_text

MODEL=Path(__file__).with_name('resources')/'formation-evaluation-dashboard-v2.xlsx'
DASH='—'
UNAVAILABLE=[]

def literal(value):return excel_text(str(value)) if value is not None else DASH
def number(value):return float(value) if isinstance(value,Decimal) else value if value is not None else DASH
def pct(value):return number(value/100) if value is not None else DASH  # display units only

def fit(sheet,address,values):
    cell=sheet[address];merged=next((m for m in sheet.merged_cells.ranges if m.min_row==cell.row and m.min_col==cell.column),None)
    columns=range(cell.column,(merged.max_col if merged else cell.column)+1);width=0
    for col in columns:
        dim=next((d for d in sheet.column_dimensions.values() if (d.min or 0)<=col<=(d.max or 0)),None)
        width+=int((dim.width if dim else 8.43)*7+5)
    try:
        from PIL import ImageFont
        font=ImageFont.truetype(str(Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/('calibrib.ttf' if cell.font.bold else 'calibri.ttf')),round((cell.font.sz or 11)*4/3))
        measure=font.getlength
    except (OSError,ImportError):measure=lambda text:len(text)*(cell.font.sz or 11)*.7
    maximum=1
    for value in values:
        count=1;line=''
        for word in str(value).split():
            proposed=(line+' '+word).strip()
            if line and measure(proposed)>width-10:count+=1;line=word
            else:line=proposed
        maximum=max(maximum,count)
    cell.alignment=Alignment(horizontal=cell.alignment.horizontal or 'left',vertical='center',wrap_text=True)
    sheet.row_dimensions[cell.row].height=max(sheet.row_dimensions[cell.row].height or 19.5,maximum*(cell.font.sz or 11)*1.15+3)

def layout(sheet,questions,comparisons,dimensions):
    """Reflow existing V2 rows, cloning their own styles and merged geometry."""
    cells=[(c.row,c.column,c.value,copy(c._style),copy(c.alignment)) for row in sheet for c in row if not isinstance(c,MergedCell)]
    heights={r:d.height for r,d in sheet.row_dimensions.items()}
    merges=[(r.min_row,r.max_row,r.min_col,r.max_col) for r in sheet.merged_cells.ranges]
    extra_d=max(0,dimensions-4);extra_c=max(0,math.ceil(comparisons/2)-1);qdelta=questions-15
    def target(r):
        if 29<=r<=43:return None
        return r+(extra_d if r>=20 else 0)+(extra_c if r>=26 else 0)+(qdelta if r>=44 else 0)
    for merged in list(sheet.merged_cells.ranges):sheet.unmerge_cells(str(merged))
    sheet._cells.clear();sheet.row_dimensions.clear()
    def clone(source,destination):
        sheet.row_dimensions[destination].height=heights.get(source,19.5)
        for r,c,value,style,alignment in cells:
            if r!=source:continue
            cell=sheet.cell(destination,c);cell.value=None if isinstance(value,str) and value.startswith('=') else value;cell._style=copy(style);cell.alignment=copy(alignment)
    for r in range(1,48):
        if target(r) is not None:clone(r,target(r))
    for i in range(extra_d):clone(19,20+i)
    for i in range(extra_c):clone(25,target(25)+1+i)
    qstart=29+extra_d+extra_c
    for i in range(questions):clone(29+min(i,14),qstart+i)
    for a,b,c,d in merges:
        if 29<=a<=43:continue
        if target(a) is not None and target(b) is not None:sheet.merge_cells(start_row=target(a),end_row=target(b),start_column=c,end_column=d)
    for i in range(extra_d):sheet.merge_cells(start_row=20+i,end_row=20+i,start_column=2,end_column=5);sheet.merge_cells(start_row=20+i,end_row=20+i,start_column=6,end_column=9)
    for i in range(extra_c):
        r=target(25)+1+i
        for c,d in [(2,5),(7,9),(12,15),(16,18)]:sheet.merge_cells(start_row=r,end_row=r,start_column=c,end_column=d)
    for i in range(questions):
        r=qstart+i
        for c,d in [(2,8),(9,10),(11,12),(13,15),(16,18)]:sheet.merge_cells(start_row=r,end_row=r,start_column=c,end_column=d)
    return dict(question_start=qstart,comparison_start=25+extra_d,comparison_header=24+extra_d,
        dimension_extra=extra_d,note=44+extra_d+extra_c+qdelta,footer=46+extra_d+extra_c+qdelta,
        last=47+extra_d+extra_c+qdelta)

def unique_scopes(summary,scopes):
    result=[('Geral',summary,{})];used={'Geral'}
    for label,data,meta in scopes or []:
        clean=str(label);suffix=2
        while clean in used:clean=f'{label} ({suffix})';suffix+=1
        used.add(clean);result.append((clean,data,meta))
    if not scopes and len(summary.get('groups',[]))==1:result.append((summary['groups'][0]['code'],summary,{}))
    return result

def prepare(summary,scopes=None,selected=None,legacy=None,title='Avaliação da Formação'):
    book=load_workbook(MODEL);sheet=book['Dashboard'];sources=unique_scopes(summary,scopes)
    # Reuse the V2 short labels when they identify the same official question.
    # Full wording and stable PMFE keys remain in Dados/Perguntas. A different
    # instrument supplies its own wording, without position-based assumptions.
    canonical=lambda text:' '.join(re.sub(r'\s+N[ÃA]O\s*=\s*1\s*/\s*SIM\s*=\s*5\s*$','',str(text),flags=re.I).split()).casefold()
    short_labels={canonical(book['Dados'].cell(10+i,3).value):sheet.cell(29+i,2).value for i in range(15)}
    labels=[x[0] for x in sources];selected=selected if selected in labels else 'Geral'
    # Stable question/dimension keys across the selected, already versioned scope.
    right=[(c.row,c.column,c.value,copy(c._style),copy(c.alignment)) for row in sheet.iter_rows(min_row=16,max_row=22,min_col=12,max_col=18) for c in row if not isinstance(c,MergedCell)]
    right_merges=[(m.min_row,m.max_row,m.min_col,m.max_col) for m in sheet.merged_cells.ranges if m.min_col>=12 and 16<=m.min_row<=22]
    questions=summary['questions'];dimensions=summary['dimensions'];places=layout(sheet,len(questions),len(sources)-1,len(dimensions))
    if places['dimension_extra']:
        for merged in list(sheet.merged_cells.ranges):
            if merged.min_col>=12 and 16<=merged.min_row<=22+places['dimension_extra']:sheet.unmerge_cells(str(merged))
        for row in sheet.iter_rows(min_row=16,max_row=22+places['dimension_extra'],min_col=12,max_col=18):
            for c in row:c.value=None
        for r,c,value,style,alignment in right:
            cell=sheet.cell(r,c);cell.value=None if isinstance(value,str) and value.startswith('=') else value;cell._style=style;cell.alignment=alignment
        for a,b,c,d in right_merges:sheet.merge_cells(start_row=a,end_row=b,start_column=c,end_column=d)
    raw=book['Dados']
    for row in raw:
        for cell in row:
            if not isinstance(cell,MergedCell):cell.value=None
    # The original demo calculations are removed in every sheet of the copy.
    for row in sheet:
        for cell in row:
            if not isinstance(cell,MergedCell) and cell.data_type=='f':cell.value=None
    data=book.create_sheet('Resultados PMFE');data.sheet_state='hidden'
    fields={};rows=[]
    for label,value,meta in sources:
        gs=value.get('groups',[]);names=list(dict.fromkeys(g['title'] for g in gs));periods=list(dict.fromkeys(g.get('period','') for g in gs))
        course=names[0] if len(names)==1 else 'Avaliações das formações seleccionadas' if names else 'Avaliação da Formação'
        location=meta.get('location','') or (' / '.join(dict.fromkeys(m.get('location','') for _,_,m in sources[1:] if m.get('location'))) if label=='Geral' else '')
        scope_text=' · '.join(x for x in [location,label,' / '.join(periods)] if x)
        status='Relatório final' if value.get('status')=='final' else 'Resultados provisórios'
        rate=value.get('response_rate');extra=f"Taxa de resposta: {rate:.2f}%" if rate is not None else 'Taxa de resposta: —'
        metrics=value.get('rating_summary',{})
        values={'title':literal(course),'metadata':literal(scope_text),'scope':literal(status+' · '+extra),
            'forms':number(value.get('physical_received')),'overall':number(metrics.get('average')),'positive':pct(metrics.get('positive_percent')),
            'recommendation':pct(value.get('recommendation',{}).get('yes_percent') if value.get('recommendation') else None),
            'recommendation_note':DASH,'distribution_total':number(metrics.get('n'))}
        recommendation=value.get('recommendation')
        if recommendation and recommendation['n']:
            values['recommendation_note']=f"{recommendation['counts'][4]} Sim · {recommendation['counts'][0]} Não · {recommendation['n']} respostas válidas"
        for i in range(5):values['distribution_'+str(i)]=metrics.get('counts',[DASH]*5)[i]
        for i,d in enumerate(value['dimensions']):values['dimension_'+str(i)]=number(d['average'])
        for i,q in enumerate(value['questions']):
            values.update({f'q{i}_n':q['n'],f'q{i}_missing':number(q.get('missing')),f'q{i}_average':number(q['average']) if q['kind']=='rating' else 'Sim/Não',
                f'q{i}_positive':pct(q['yes_percent']) if q['kind']=='yesno' else pct(q.get('positive_percent'))})
        rows.append(values)
    keys=list(rows[0]);data.append(['Âmbito',*keys])
    for (label,_,_),values in zip(sources,rows):data.append([literal(label),*[values[k] for k in keys]])
    data_col={k:i+2 for i,k in enumerate(keys)}
    from openpyxl.utils import get_column_letter
    cache={};selection=labels.index(selected)
    def bind(address,key,fmt=None):
        col=get_column_letter(data_col[key]);sheet[address]=f'=IFERROR(INDEX(\'Resultados PMFE\'!{col}$2:{col}${len(sources)+1},MATCH($D$7,\'Resultados PMFE\'!$A$2:$A${len(sources)+1},0)),"—")'
        cache[address]=rows[selection][key]
        if fmt:sheet[address].number_format=fmt
    sheet['D7']=literal(selected)
    sheet.data_validations.dataValidation.clear()
    book.defined_names.add(DefinedName('_PMFE_Vistas',attr_text=f"'Resultados PMFE'!$A$2:$A${len(sources)+1}"))
    validation=DataValidation(type='list',formula1='_PMFE_Vistas',allow_blank=False);validation.showErrorMessage=True;validation.error='Seleccione um âmbito incluído na exportação.';sheet.add_data_validation(validation);validation.add(sheet['D7'])
    for addr,key,fmt in [('B3','title',None),('B4','metadata',None),('G7','scope',None),('B11','forms','0'),('G11','overall','0.00'),('M11','positive','0.00%'),('P11','recommendation','0.00%')]:bind(addr,key,fmt)
    for addr,key in [('B3','title'),('B4','metadata'),('G7','scope')]:fit(sheet,addr,[v[key] for v in rows])
    for addr in ['B12','G12','M12','P12']:fit(sheet,addr,[sheet[addr].value or ''])
    for i,d in enumerate(dimensions):
        label={'global':'Avaliação global','trainer':'Desempenho do formador'}.get(d['key'],d['title'])
        r=16+i;sheet.cell(r,2,literal(label));fit(sheet,f'B{r}',[label]);bind(f'J{r}','dimension_'+str(i),'0.00')
        sheet[f'F{r}']=f'=IF(ISNUMBER(J{r}),REPT("█",ROUND(J{r}*3,0)),"")';cache[f'F{r}']='█'*int(float(rows[selection]['dimension_'+str(i)])*3+.5) if isinstance(rows[selection]['dimension_'+str(i)],(int,float)) else ''
    for i in range(len(dimensions),4):
        for col in [2,6,10]:sheet.cell(16+i,col).value=None
    # Counts and denominators are supplied by PMFE; only bar length is drawn.
    for i in range(5):
        r=16+i;bind(f'R{r}','distribution_'+str(i),'0')
        sheet[f'O{r}']=f'=IF(AND(ISNUMBER(R{r}),ISNUMBER($R$21),$R$21>0),REPT("█",ROUND(R{r}/$R$21*14,0)),"")'
        total=rows[selection]['distribution_total'];count=rows[selection]['distribution_'+str(i)]
        cache[f'O{r}']='█'*int(count/total*14+.5) if isinstance(total,(int,float)) and total>0 and isinstance(count,(int,float)) else ''
    bind('R21','distribution_total','0');bind('B'+str(21+places['dimension_extra']),'recommendation_note')
    comparison=places['comparison_start']
    for i in range(max(2,len(sources)-1)):
        r=comparison+i//2;c=2 if i%2==0 else 12;v=7 if i%2==0 else 16
        sheet.cell(r,c).value=literal(labels[i+1]) if i+1<len(labels) else None
        sheet.cell(r,v).value=number(sources[i+1][1].get('rating_summary',{}).get('average')) if i+1<len(sources) else None
        sheet.cell(r,v).number_format='0.00'
    for i,q in enumerate(questions):
        label=short_labels.get(canonical(q['text']),q['text'])
        r=places['question_start']+i;sheet.cell(r,2,literal(label));sheet.cell(r,2).alignment=Alignment(horizontal='left',vertical='center',wrap_text=True)
        # Long real questions may wrap; all original widths, fonts and colours stay.
        fit(sheet,f'B{r}',[label])
        for col,key,fmt in [('I',f'q{i}_n','0'),('K',f'q{i}_missing','0'),('M',f'q{i}_average','0.00'),('P',f'q{i}_positive','0.00%')]:bind(col+str(r),key,fmt)
    sheet['B'+str(places['note'])]='Em falta: fichas confirmadas sem resposta. Médias e notas 4–5 excluem Sim/Não; nesta pergunta apresenta-se a percentagem Sim.'
    sheet['B'+str(places['footer'])]='Resultados: PMFE · Dados e critérios da plataforma · Âmbitos disponíveis no selector · Modelo PMFE: conciliação'
    # Preserve the model's documented input cells and merged geometry. Extra
    # groups extend the matrix to the right, never overwriting Geral (N:R).
    raw['A1']='Resultados apurados pela PMFE';raw['A2']='Valores fornecidos pelo serviço da plataforma; sem recálculo de indicadores no Excel.'
    raw['A3']='Grupo';raw['B3']='Fichas confirmadas';raw['D3']='Período'
    group_sources=sources[1:]
    for i in range(2):
        r=4+i;item=group_sources[i] if i<len(group_sources) else None
        raw.cell(r,1,literal(item[0]) if item else DASH);raw.cell(r,2,number(item[1]['confirmed']) if item else DASH)
        raw.cell(r,4,literal(' / '.join(g.get('period','') for g in item[1]['groups'])) if item else DASH)
    raw['A6']='Geral';raw['B6']=number(summary['confirmed']);raw['D6']=literal(' / '.join(dict.fromkeys(g.get('period','') for g in summary['groups'])))
    raw['A8']='Perguntas do instrumento';raw['A9']='Código';raw['B9']='Dimensão';raw['C9']='Pergunta'
    blocks=[]
    for i in range(2):blocks.append((4+5*i,group_sources[i] if i<len(group_sources) else None))
    blocks.append((14,sources[0]))
    for i,item in enumerate(group_sources[2:]):
        col=32+5*i;blocks.append((col,item));raw.merge_cells(start_row=8,end_row=8,start_column=col,end_column=col+4)
        r=max(29,12+len(questions))+i
        for dest,src in [(1,1),(2,2),(4,4)]:raw.cell(r,dest)._style=copy(raw.cell(4,src)._style)
        raw.cell(r,1,literal(item[0]));raw.cell(r,2,number(item[1]['confirmed']));raw.cell(r,4,literal(' / '.join(g.get('period','') for g in item[1]['groups'])));raw.merge_cells(start_row=r,end_row=r,start_column=4,end_column=10)
    for col,item in blocks:
        raw.cell(8,col,literal(item[0]) if item else DASH)
        for k in range(5):
            c=raw.cell(9,col+k,k+1)
            if col>=32:
                c._style=copy(raw.cell(9,4+k)._style)
                dim=next((d for d in raw.column_dimensions.values() if (d.min or 0)<=4+k<=(d.max or 0)),None)
                raw.column_dimensions[get_column_letter(col+k)].width=dim.width if dim else 8.43
    raw['S8']='Auditoria PMFE';raw['W8']='Âmbito no momento da exportação: '+selected
    for col,label in [(19,'Válidas · grupo 1'),(20,'Média · grupo 1'),(21,'Válidas · grupo 2'),(22,'Média · grupo 2')]:raw.cell(9,col,label)
    for k in range(5):raw.cell(9,23+k,k+1)
    for col,label in [(28,'Válidas'),(29,'Média /5'),(30,'Positivas / Sim'),(31,'Em falta')]:raw.cell(9,col,label)
    for merged in list(raw.merged_cells.ranges):
        if merged.min_row>=10 and merged.min_row<=9+len(questions):raw.unmerge_cells(str(merged))
    selected_data=sources[selection][1]
    for i,q in enumerate(questions,10):
        if i>24:
            for col in range(1,32):raw.cell(i,col)._style=copy(raw.cell(24,col)._style)
            raw.row_dimensions[i].height=raw.row_dimensions[24].height
        raw.cell(i,1,literal(q['key']));raw.cell(i,2,literal(q['section']));raw.cell(i,3,literal(q['text']))
        for col,item in blocks:
            current=next((x for x in item[1]['questions'] if x['key']==q['key']),None) if item else None
            for k in range(5):
                cell=raw.cell(i,col+k,current['counts'][k] if current else DASH)
                if col>=32:cell._style=copy(raw.cell(min(i,24),4+k)._style)
        for j in range(2):
            current=next((x for x in group_sources[j][1]['questions'] if x['key']==q['key']),None) if j<len(group_sources) else None
            raw.cell(i,19+2*j,current['n'] if current else DASH);raw.cell(i,20+2*j,number(current['average']) if current and current['kind']=='rating' else 'Sim/Não' if current else DASH)
            raw.cell(i,20+2*j).number_format='0.00'
        current=next(x for x in selected_data['questions'] if x['key']==q['key'])
        for k in range(5):raw.cell(i,23+k,current['counts'][k])
        raw.cell(i,28,current['n']);raw.cell(i,29,number(current['average']) if current['kind']=='rating' else 'Sim/Não');raw.cell(i,30,pct(current['yes_percent']) if current['kind']=='yesno' else pct(current.get('positive_percent')));raw.cell(i,31,number(current.get('missing')))
        raw.cell(i,29).number_format='0.00';raw.cell(i,30).number_format='0.00%'
    instructions=book['Modelo PMFE'];instructions['D5']='Dashboard B3/B4: formação e âmbito real; G7: estado e taxa de resposta da PMFE.'
    instructions['D6']='Dados B4:B5/D4:D6: grupos, fichas confirmadas e períodos. D:H/I:M: contagens dos grupos; N:R: Geral da PMFE. Grupos adicionais a partir de AF.'
    instructions['D7']='Resultados PMFE: valores pré-apurados; o selector apenas escolhe a linha correspondente ao âmbito.'
    instructions['D8']='A PMFE é a única referência de cálculo, denominadores e respostas em falta. As fórmulas de demonstração foram removidas.'
    instructions['D9']='Sem respostas válidas, médias e percentagens ficam com travessão. Em falta usa fichas confirmadas, sem incluir rascunhos ou anuladas.'
    instructions['D10']='Quantidade de grupos, dimensões e perguntas carregada dinamicamente da avaliação seleccionada.'
    instructions['D11']='Dados demonstrativos removidos. Geral recebe a consolidação fornecida pela PMFE, sem média de médias.'
    instructions['D12']='A PMFE fornece média global ponderada por respostas 1–5, notas 4–5, distribuição, faltas por pergunta e médias por grupo. Sim/Não fica separado.'
    instructions['D13']='PDF gerado a partir das células e do visual da folha Dashboard preenchida; ficha oficial em branco inalterada.'
    if legacy:
        for old in legacy:
            new=book.create_sheet(old.title)
            for row in old:
                for c in row:
                    if isinstance(c,MergedCell):continue
                    dest=new.cell(c.row,c.column,c.value)
                    for attribute in ['font','fill','border','alignment','protection']:setattr(dest,attribute,copy(getattr(c,attribute)))
                    dest.number_format=c.number_format
            for key,dimension in old.column_dimensions.items():new.column_dimensions[key].width=dimension.width
    sheet.print_area=f'B2:R{places["footer"]}';sheet.sheet_properties.pageSetUpPr.fitToPage=True
    sheet.page_setup.orientation='portrait';sheet.page_setup.paperSize=sheet.PAPERSIZE_A4;sheet.page_setup.fitToWidth=1;sheet.page_setup.fitToHeight=0
    book.active=0;book.calculation=CalcProperties(calcMode='auto',fullCalcOnLoad=True)
    book.properties.title=title;book.properties.subject='Avaliação da Formação';book.properties.creator='PMFE';book.properties.lastModifiedBy='PMFE'
    book.properties.description='Exportação do âmbito '+selected+' com resultados fornecidos pela PMFE.'
    book.properties.keywords='PMFE, PROÁGUA, EPAL'
    result=BytesIO();book.save(result)
    return with_cache(result.getvalue(),cache),dict(places=places,cache=cache,selected=selected,labels=labels)

def with_cache(raw,cache):
    ns='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}';out=BytesIO()
    with zipfile.ZipFile(BytesIO(raw)) as src,zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            data=src.read(info.filename)
            if info.filename=='xl/worksheets/sheet1.xml':
                root=ET.fromstring(data)
                for c in root.iter(ns+'c'):
                    if c.get('r') not in cache:continue
                    value=cache[c.get('r')];v=c.find(ns+'v')
                    if v is None:v=ET.SubElement(c,ns+'v')
                    if isinstance(value,(int,float)):c.set('t','n');v.text=str(value)
                    else:c.set('t','str');v.text=str(value)
                data=ET.tostring(root,encoding='utf-8',xml_declaration=True)
            dst.writestr(info,data)
    return out.getvalue()

def pdf(raw):
    """Render actual Dashboard cells, styles, merged ranges and cached values."""
    from .formation_survey_sheet_pdf import render
    return render(raw)
