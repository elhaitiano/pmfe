from io import BytesIO
from html import escape
from decimal import Decimal
import re
from django.http import HttpResponse
from django.utils import timezone
from .direct_assessments import excel_text

def response(raw,kind,name):
    result=HttpResponse(raw,content_type='application/pdf' if kind=='pdf' else 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    result['Content-Disposition']=f'attachment; filename="{name}.{kind}"';result['Cache-Control']='private, no-store';result['X-Content-Type-Options']='nosniff';return result

def safe_comment(text):
    text=re.sub(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}', '[contacto omitido]',text)
    return re.sub(r'(?<!\d)(?:\+?244[ -]?)?9(?:[ -]?\d){8}(?!\d)','[contacto omitido]',text)

def legacy_export(summary,kind,title='Avaliação da Formação'):
    title += ' — Relatório final' if summary.get('status')=='final' else ' — Resultados provisórios'
    stamp=timezone.localtime().strftime('%d/%m/%Y | %H:%M')
    if kind=='xlsx':
        from openpyxl import Workbook
        from openpyxl.styles import Font,PatternFill
        from openpyxl.workbook.properties import CalcProperties
        book=Workbook();book.calculation=CalcProperties(calcId=191029,fullCalcOnLoad=True)
        sheet=book.active;sheet.title='Resumo';sheet.append([excel_text(title),stamp]);sheet.append(['Participações registadas',summary['participants']]);sheet.append(['Fichas confirmadas',summary['received']]);sheet.append(['Respostas válidas',summary['valid_responses']]);sheet.append(['Rascunhos excluídos',summary['drafts']]);sheet.append(['Percentagem','Conversão média /5 ×100; não é taxa de pessoas satisfeitas.'])
        sheet.append(['Dimensão','Respostas válidas','Média /5','Escala convertida (%)'])
        for d in summary['dimensions']:sheet.append([d['title'],d['n'],d['average'],d['percent']])
        rec=summary['recommendation'];sheet.append(['Recomendação — Sim (%)',rec['yes_percent'] if rec else None])
        rating=summary.get('rating_summary',{})
        sheet.append(['Média global das respostas 1–5 /5',rating.get('average')]);sheet.append(['Notas 4–5 (%)',rating.get('positive_percent')]);sheet.append(['Respostas válidas 1–5',rating.get('n')])
        for i,count in enumerate(rating.get('counts',[]),1):sheet.append([f'Nota {i} — respostas',count])
        sheet=book.create_sheet('Perguntas');sheet.append(['Pergunta','1 / Não','2','3','4','5 / Sim','Respostas válidas','Média /5','Escala convertida (%)','Fórmula verificável da média','Recomendação Sim (%)','Notas 4–5 (%)','Em falta','Notas 4–5 — respostas'])
        for i,q in enumerate(summary['questions'],2):
            formula=f'=IF(ISNUMBER(H{i}),H{i},"")'
            sheet.append([excel_text(q['text']),*q['counts'],q['n'],q['average'] if q['kind']=='rating' else None,q['percent'] if q['kind']=='rating' else None,formula if q['kind']=='rating' else None,q['yes_percent'],q.get('positive_percent'),q.get('missing'),q.get('positive_n')])
        sheet=book.create_sheet('Grupos');sheet.append(['Grupo','Formação','Código da formação','Período','Formador','Participantes','Fichas físicas recebidas','Confirmadas','Fichas válidas','Taxa de resposta (%)','Estado','Conclusão','Média global /5','Respostas 1–5','Notas 4–5 (%)'])
        for g in summary['groups']:sheet.append([excel_text(g['code']),excel_text(g['title']),excel_text(g.get('course_code','')),g.get('period',''),excel_text(g.get('trainer','')),g.get('participants'),g.get('physical_received'),g['received'],g.get('valid_forms'),g.get('response_rate'),g.get('state',''),g.get('closed_at',''),g.get('rating_average'),g.get('rating_answers'),g.get('rating_positive_percent')])
        sheet=book.create_sheet('Controlo');sheet.append(['Indicador','Resultado'])
        for key,label in [('status','Estado do relatório'),('physical_received','Fichas físicas recebidas'),('introduced','Fichas introduzidas'),('confirmed','Confirmadas'),('valid_forms','Fichas válidas únicas'),('response_rate','Taxa de resposta (%)'),('pending_confirmation','Por confirmar'),('unentered','Por introduzir'),('annulled','Anuladas')]:sheet.append([label,summary.get(key)])
        sheet.append(['Definição da taxa','Fichas confirmadas com pelo menos uma resposta / participações dos grupos seleccionados × 100. Não mede pessoas únicas entre grupos.'])
        sheet.append(['Em branco','Não entra no denominador da pergunta; não recebe zero.'])
        for warning in summary.get('warnings',[]):sheet.append(['Conferência',excel_text(warning)])
        sheet=book.create_sheet('Sugestões');sheet.append(['Tipo','Texto sem associação nominal'])
        for c in summary['comments']:sheet.append([c['kind'],excel_text(safe_comment(c['text']))])
        for sheet in book:
            sheet.freeze_panes='A2';sheet.auto_filter.ref=sheet.dimensions
            for cell in sheet[1]:cell.font=Font(color='FFFFFF',bold=True);cell.fill=PatternFill('solid',fgColor='073B75')
            for col in sheet.columns:sheet.column_dimensions[col[0].column_letter].width=min(75,max(16,max(len(str(c.value or '')) for c in col)+2))
        out=BytesIO();book.save(out);return response(out.getvalue(),'xlsx','PMFE_Avaliacao_Formacao')
    from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle,KeepTogether
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.graphics.shapes import Drawing,Rect,String
    out=BytesIO();styles=getSampleStyleSheet();story=[Paragraph(escape(title),styles['Title']),Paragraph(stamp,styles['Normal']),Spacer(1,12)]
    story.append(Paragraph(f"Participações registadas: {summary['participants']} · Fichas confirmadas: {summary['received']} · Respostas válidas: {summary['valid_responses']}",styles['Normal']))
    story.append(Paragraph('Percentagens: conversão da média /5 ×100, não percentagem de participantes satisfeitos.',styles['Normal']))
    rate=summary.get('response_rate')
    story.append(Paragraph(f"Fichas físicas recebidas: {summary.get('physical_received') if summary.get('physical_received') is not None else 'Por confirmar'} · Fichas válidas: {summary.get('valid_forms') if summary.get('valid_forms') is not None else 'Por confirmar'} · Taxa de resposta: {f'{rate:.2f}%' if rate is not None else 'Sem dados'}",styles['Normal']))
    story.append(Paragraph('Taxa de resposta = fichas confirmadas com alguma resposta / participações dos grupos seleccionados ×100.',styles['Normal']))
    for g in summary['groups']:
        line=f"{g['title']} · Código: {g.get('course_code') or 'Não indicado'} · Grupo: {g['code']} · {g.get('period','')} · Formador: {g.get('trainer','')} · Participantes: {g.get('participants','')} · Recebidas: {g.get('physical_received') if g.get('physical_received') is not None else 'Por confirmar'} · Válidas: {g.get('valid_forms') if g.get('valid_forms') is not None else 'Por confirmar'}"
        if g.get('closed_at'):line+=' · Conclusão: '+g['closed_at']
        story.append(Spacer(1,8));story.append(Paragraph(escape(line),styles['Normal']))
    for warning in summary.get('warnings',[]):story.append(Paragraph(escape(warning),styles['Normal']))
    drawing=Drawing(475,130)
    for i,d in enumerate(summary['dimensions']):
        y=110-i*30;value=float(d['percent'] or 0)
        drawing.add(String(0,y,d['title'],fontSize=8));drawing.add(Rect(200,y-2,200,11,fillColor=colors.HexColor('#eaf1fa'),strokeColor=None));drawing.add(Rect(200,y-2,value*2,11,fillColor=colors.HexColor('#087bbd'),strokeColor=None));drawing.add(String(407,y,'Sem dados' if d['average'] is None else f"{d['average']:.2f}/5",fontSize=8))
    story.append(Spacer(1,12));story.append(drawing)
    data=[['Pergunta','n','Média /5','% escala / Sim']]
    for q in summary['questions']:
        value=q['yes_percent'] if q['kind']=='yesno' else q['percent']
        data.append([Paragraph(escape(q['text']),styles['BodyText']),str(q['n']),'—' if q['average'] is None or q['kind']=='yesno' else f"{q['average']:.2f}",'Sem dados' if value is None else f'{value:.2f}%'])
    table=Table(data,colWidths=[325,32,60,70],repeatRows=1);table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#073B75')),('TEXTCOLOR',(0,0),(-1,0),colors.white),('VALIGN',(0,0),(-1,-1),'TOP'),('GRID',(0,0),(-1,-1),.25,colors.HexColor('#d5dfed')),('FONTSIZE',(0,0),(-1,-1),8),('BOTTOMPADDING',(0,0),(-1,-1),7)]));story.append(table)
    if summary['comments']:
        story.append(Spacer(1,14));story.append(Paragraph('Sugestões — sem associação nominal',styles['Heading2']))
        for c in summary['comments']:story.append(Paragraph(escape(safe_comment(c['text'])),styles['BodyText']));story.append(Spacer(1,6))
    def footer(canvas,doc):canvas.setFont('Helvetica',8);canvas.drawString(40,24,'EPAL | PROÁGUA');canvas.drawRightString(555,24,f'Pág. {doc.page}')
    SimpleDocTemplate(out,pagesize=A4,leftMargin=40,rightMargin=40,topMargin=35,bottomMargin=40).build(story,onFirstPage=footer,onLaterPages=footer)
    return response(out.getvalue(),'pdf','PMFE_Avaliacao_Formacao')


def export(summary,kind,title='Avaliação da Formação',*,scopes=None,selected=None):
    from .formation_survey_v2 import prepare,pdf
    from openpyxl import load_workbook
    legacy=load_workbook(BytesIO(legacy_export(summary,'xlsx',title).content))
    raw,_=prepare(summary,scopes,selected,legacy,title)
    return response(raw if kind=='xlsx' else pdf(raw),kind,'PMFE_Avaliacao_Formacao')
