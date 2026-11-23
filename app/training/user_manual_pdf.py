"""Editorial rendering of the user manual; no business queries or writes."""
import io
from pathlib import Path
from xml.sax.saxutils import escape
from django.conf import settings
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate,PageTemplate,Frame,Paragraph,Spacer,PageBreak,
                               NextPageTemplate,Image,KeepTogether,LongTable,TableStyle)
from reportlab.platypus.tableofcontents import TableOfContents
from reportlab.lib.utils import ImageReader

NAVY='#002b5c';BLUE='#005cbd';MINT='#41e4c0'

class NamedIndex(TableOfContents):
    def __init__(self,event):
        super().__init__();self.event=event
    def notify(self,kind,stuff):
        if kind==self.event:self.addEntry(*stuff)

class ManualDoc(BaseDocTemplate):
    def beforeDocument(self):self.references=[]
    def afterFlowable(self,flowable):
        item=getattr(flowable,'manual_ref',None)
        if not item:return
        event,level,label,key=item
        self.canv.bookmarkPage(key)
        self.notify(event,(level,escape(label),self.page,key))
        self.references.append(dict(kind=event,title=label,page=self.page,key=key))
        if event=='TOCEntry':self.canv.addOutlineEntry(label,key,level=0,closed=False)

def render(data):
    root=Path(settings.BASE_DIR);fonts=root/'static/pmf/fonts'
    for name,filename in [('ManualPMFE','epal-jakarta-1.ttf'),('ManualPMFEBold','epal-jakarta-4.ttf')]:
        if name not in pdfmetrics.getRegisteredFontNames():pdfmetrics.registerFont(TTFont(name,str(fonts/filename)))
    text=ParagraphStyle('ManualBody',fontName='ManualPMFE',fontSize=9,leading=14,spaceAfter=8,textColor=colors.HexColor(NAVY))
    heading=ParagraphStyle('ManualHeading',parent=text,fontName='ManualPMFEBold',fontSize=17,leading=23,spaceBefore=8,spaceAfter=14,keepWithNext=True)
    sub=ParagraphStyle('ManualSub',parent=text,fontName='ManualPMFEBold',fontSize=10.5,leading=16,spaceBefore=14,spaceAfter=8,textColor=colors.HexColor(BLUE),keepWithNext=True)
    note=ParagraphStyle('ManualNote',parent=text,backColor=colors.HexColor('#eaf9f5'),borderPadding=8,spaceBefore=9,spaceAfter=16)
    caption=ParagraphStyle('ManualCaption',parent=text,fontSize=8,leading=12,textColor=colors.HexColor(BLUE),spaceBefore=6,spaceAfter=13)
    cell=ParagraphStyle('ManualCell',parent=text,fontSize=7.5,leading=11,spaceAfter=0)
    whitecell=ParagraphStyle('ManualCellWhite',parent=cell,fontName='ManualPMFEBold',textColor=colors.white)
    tocstyle=ParagraphStyle('ManualIndex',parent=text,fontSize=9,leading=15,leftIndent=0,firstLineIndent=0,rightIndent=30,spaceBefore=4,spaceAfter=3)
    out=io.BytesIO();doc=ManualDoc(out,pagesize=A4,leftMargin=18*mm,rightMargin=18*mm,topMargin=22*mm,bottomMargin=20*mm,title=data['title'],author='EPAL · PMFE')
    width,height=A4;logo=root/'static/pmf/epal-oficial.png'
    def footer(c,doc):
        c.saveState();c.setStrokeColor(colors.HexColor(MINT));c.setLineWidth(1.2);c.line(18*mm,283*mm,192*mm,283*mm)
        c.setFillColor(colors.HexColor(NAVY));c.setFont('ManualPMFE',7);c.drawString(18*mm,286*mm,'EPAL | PMFE · Manual de Utilização')
        c.drawString(18*mm,12*mm,data.get('edition',''));c.drawRightString(192*mm,12*mm,'Pág. '+str(doc.page));c.restoreState()
    def cover(c,doc):
        c.saveState()
        for i in range(220):
            t=i/219;c.setFillColor(colors.Color(.005+.015*t,.10+.19*t,.23+.28*t));c.rect(0,i*height/220,width,height/220+1,stroke=0,fill=1)
        # Water-inspired curves, drawn locally with the approved blue/green palette.
        for base,colour in [(35,'#07518a'),(-8,'#117da0'),(-42,'#24b7b8')]:
            c.setFillColor(colors.HexColor(colour));path=c.beginPath();path.moveTo(0,base*mm);path.curveTo(55*mm,(base+35)*mm,110*mm,(base-15)*mm,width,(base+27)*mm);path.lineTo(width,0);path.lineTo(0,0);path.close();c.drawPath(path,stroke=0,fill=1)
        c.setFillColor(colors.white);c.roundRect(20*mm,221*mm,65*mm,47*mm,5*mm,stroke=0,fill=1)
        c.drawImage(str(logo),24*mm,225*mm,width=57*mm,height=39*mm,preserveAspectRatio=True,anchor='c',mask='auto')
        c.setFont('ManualPMFEBold',12);c.drawRightString(189*mm,252*mm,'EPAL · PROÁGUA')
        c.setFont('ManualPMFE',8);c.drawRightString(189*mm,245*mm,'Gestão integrada da formação')
        c.setFillColor(colors.HexColor(MINT));c.setFont('ManualPMFEBold',16);c.drawString(20*mm,194*mm,'PMFE')
        c.setFillColor(colors.white);c.setFont('ManualPMFEBold',36);c.drawString(20*mm,171*mm,'Manual de');c.drawString(20*mm,154*mm,'Utilização')
        c.setStrokeColor(colors.HexColor(MINT));c.setLineWidth(3);c.line(20*mm,143*mm,80*mm,143*mm)
        c.setFont('ManualPMFE',13);c.drawString(20*mm,129*mm,'Guia operacional completo')
        c.setFont('ManualPMFE',10)
        for i,line in enumerate(['Do primeiro acesso aos resultados.','Planeamento · Assiduidade · Avaliação','Certificação · Documentos · Indicadores']):c.drawString(20*mm,(113-i*8)*mm,line)
        c.setFont('ManualPMFEBold',10);c.drawString(20*mm,69*mm,'Versão principal da plataforma')
        c.setFont('ManualPMFE',9);c.drawString(20*mm,61*mm,'Novembro de 2026 · Uso interno')
        c.restoreState()
    frame=lambda:Frame(18*mm,20*mm,174*mm,255*mm,id='body',leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0)
    doc.addPageTemplates([PageTemplate(id='cover',frames=[frame()],onPage=cover),PageTemplate(id='body',frames=[frame()],onPage=footer)])
    P=lambda value,style=text:Paragraph(escape(str(value)),style)
    def H(label,key,event='TOCEntry',level=0):
        paragraph=P(label,heading if event=='TOCEntry' else caption);paragraph.manual_ref=(event,level,label,key);return paragraph
    story=[Spacer(1,2*mm),NextPageTemplate('body'),PageBreak()]
    # The inside front cover carries editorial information, not an invented approval.
    story.extend([P('Contracapa · Ficha editorial',heading),Image(str(logo),width=44*mm,height=31*mm),Spacer(1,9*mm),P(data['title'],heading)])
    labels=[('Entidade','organisation'),('Programa','programme'),('Edição','version'),('Destinatários','audience'),('Natureza do documento','status'),('Privacidade','privacy'),('Manutenção','maintenance'),('Leitura recomendada','reading')]
    for label,key in labels:story.extend([P(label,sub),P(data['editorial'][key])])
    story.append(PageBreak())
    indices=[]
    for title,event in [('Índice geral','TOCEntry'),('Índice de figuras','FigureEntry'),('Índice de tabelas','TableEntry')]:
        story.append(P(title,heading));index=NamedIndex(event);index.levelStyles=[tocstyle];index.dotsMinLevel=0;story.append(index);indices.append(index);story.append(PageBreak())
    for front in data.get('frontmatter',[]):
        story.append(H(front['title'],front['id']))
        for paragraph in front['paragraphs']:story.append(P(paragraph))
    story.append(PageBreak())
    def add_figure(image,title,number,key):
        path=root/'manual_assets'/image
        if not path.is_file():raise FileNotFoundError(path)
        w,h=ImageReader(str(path)).getSize();limitw=174*mm;limith=155*mm;scale=min(limitw/w,limith/h)
        label=f'Figura {number} — {title}'
        story.append(KeepTogether([Image(str(path),width=w*scale,height=h*scale),H(label,key,'FigureEntry')]))
    for section in data['sections']:
        story.append(H(section['title'],section['id']))
        for i,step in enumerate(section['steps'],1):story.append(P(f'{i}. {step}'))
        example=section.get('example_case')
        if example:
            story.append(KeepTogether([P('Exemplo guiado — '+example['title'],sub),P('Situação: '+example['scenario'])]))
            for i,step in enumerate(example['steps'],1):story.append(P(f'{i}. {step}'))
            for label,key in [('Resultado esperado','result'),('O que conferir','check'),('Erro a evitar','avoid')]:story.append(P(label+': '+example[key]))
        for kpi in section.get('indicators',[]):
            story.append(KeepTogether([P(kpi['name'],sub),P('Definição: '+kpi['meaning'])]))
            for label,key in [('Cálculo','formula'),('Fonte e critérios','criteria'),('Exemplo','example'),('Interpretação','reading')]:story.append(P(label+': '+kpi[key]))
        for table in section.get('tables',[]):
            story.append(H(f'Tabela {table["number"]} — {table["title"]}','table-'+table['id'],'TableEntry'))
            rows=[[P(c,whitecell) for c in table['headers']]]+[[P(c,cell) for c in row] for row in table['rows']]
            weights=table.get('widths',[1]*len(rows[0]));total=sum(weights)
            t=LongTable(rows,colWidths=[174*mm*w/total for w in weights],repeatRows=1,hAlign='LEFT')
            t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor(NAVY)),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.HexColor('#f0f7fc'),colors.white]),('LINEBELOW',(0,0),(-1,0),1,colors.HexColor(MINT)),('GRID',(0,1),(-1,-1),.35,colors.HexColor('#d9e6ef')),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),7),('RIGHTPADDING',(0,0),(-1,-1),7),('TOPPADDING',(0,0),(-1,-1),7),('BOTTOMPADDING',(0,0),(-1,-1),7)]))
            story.extend([t,Spacer(1,7)])
            if table.get('note'):story.append(P(table['note'],caption))
        if section.get('important'):story.append(P(section['important'],note))
        if section.get('image'):add_figure(section['image'],section['image_alt'],section['figure_number'],'fig-'+section['id'])
        for f in section.get('figures',[]):add_figure(f['image'],f['title'],f['number'],f['id'])
        story.append(Spacer(1,14))
    doc.multiBuild(story,maxPasses=8)
    return out.getvalue()
