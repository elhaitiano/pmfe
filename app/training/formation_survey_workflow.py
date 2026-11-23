"""Administrative workflow. All writes share the planning reservation lock.

Physical collection, entry, confirmation and statistical validity are separate.
Closed reports use a hashed, anonymous snapshot; reopening never removes audit.
"""
import json
import secrets
from decimal import Decimal
from django.core import signing
from django.core.exceptions import ValidationError
from django.utils import timezone
from .formation_questionnaire import digest,question_metrics,SCHEMA,supplementary_metrics
from . import formation_survey_service as service

def ensure_open(survey):
    if survey.state!='open':raise ValidationError('Avaliação concluída. É necessária uma reabertura autorizada.')

def progress(survey,employee_ids=None):
    participants=service.group_people(survey.group)
    if employee_ids is not None:participants=participants.filter(pk__in=employee_ids)
    participants=participants.count();valid=0;introduced=0;confirmed=0;drafts=0;annulled=0
    if survey.mode=='individual':
        rows=survey.responses.all()
        if employee_ids is not None:rows=rows.filter(employee_id__in=employee_ids)
        for row in rows:
            if row.state=='void':annulled+=1;continue
            introduced+=1
            if row.state=='draft':drafts+=1;continue
            confirmed+=1
            if any(v is not None for v in row.answers.values()) or row.improvements.strip() or row.future_training.strip():valid+=1
    else:
        row=getattr(survey,'aggregate',None)
        if row:
            if row.state=='void':annulled=row.received_forms
            else:
                introduced=row.received_forms
                if row.state=='draft':drafts=introduced
                else:
                    confirmed=introduced
                    maximum=max((sum(v or 0 for v in a) for a in row.counts.values()),default=0)
                    total=sum(sum(v or 0 for v in a) for a in row.counts.values())
                    upper=confirmed if row.improvements.strip() or row.future_training.strip() else min(confirmed,total)
                    valid=row.valid_forms if row.valid_forms is not None else maximum if maximum==upper else None
    # A nominal filter does not establish how many anonymous physical forms
    # came from that population. Do not allocate physical forms by inference.
    physical=survey.physical_forms_received if employee_ids is None else None
    pending=max(physical-confirmed,0) if physical is not None else None
    unentered=max(physical-introduced,0) if physical is not None else None
    warnings=[]
    if physical is None:warnings.append('Número de fichas físicas recebidas por confirmar.')
    else:
        if physical>participants:warnings.append(f'{physical} fichas recebidas para {participants} participantes: conferir o âmbito.')
        if introduced>physical:warnings.append('Existem mais fichas introduzidas do que fichas físicas declaradas.')
        if pending:warnings.append(f'{pending} ficha(s) recebida(s) ainda sem confirmação, incluindo rascunhos.')
    if drafts:warnings.append(f'{drafts} rascunho(s) excluído(s) dos resultados.')
    if valid is not None and confirmed>valid:warnings.append('Existem fichas confirmadas inteiramente em branco.')
    if valid is None:warnings.append('As contagens agregadas não permitem apurar fichas válidas únicas; conferir esse total.')
    rate=Decimal(valid)*100/participants if participants and valid is not None else None
    if rate is not None and rate>100 and not any('conferir o âmbito' in w for w in warnings):warnings.append('Taxa de resposta acima de 100%; conferir o âmbito dos respondentes.')
    return dict(participants=participants,physical_received=physical,introduced=introduced,confirmed=confirmed,valid_forms=valid,
        drafts=drafts,annulled=annulled,pending_confirmation=pending,unentered=unentered,response_rate=rate,warnings=warnings)

def metadata(survey,p):
    g=survey.group;course=g.course
    return dict(id=g.pk,code=g.code,title=g.title,course_code=getattr(course,'code','') or '',
        period=f'{g.start:%d/%m/%Y} – {g.end:%d/%m/%Y}',trainer=g.trainer or '',mode=survey.mode,
        state=survey.state,closed_at=timezone.localtime(survey.closed_at).strftime('%d/%m/%Y | %H:%M') if survey.closed_at else '',
        received=p['confirmed'],**{k:p[k] for k in ['participants','physical_received','confirmed','valid_forms','response_rate']})

def live(survey,employee_ids=None):
    data=service.live_summary([survey],employee_ids);p=progress(survey,employee_ids)
    data.update(p);data['groups']=[metadata(survey,p)];data['status']='provisional';return data

def freeze(data):return json.loads(json.dumps(data,ensure_ascii=False,default=str))

def restore(snapshot):
    data=freeze(snapshot)
    for row in data.get('questions',[])+data.get('dimensions',[]):
        for key in ['average','percent','yes_percent']:
            if row.get(key) is not None:row[key]=Decimal(str(row[key]))
    for row in data.get('groups',[]):
        if row.get('response_rate') is not None:row['response_rate']=Decimal(str(row['response_rate']))
    if data.get('response_rate') is not None:data['response_rate']=Decimal(str(data['response_rate']))
    data['recommendation']=next((q for q in data['questions'] if q['kind']=='yesno'),None)
    return data

def consolidated(surveys,employee_ids=None):
    versions={s.questionnaire_digest for s in surveys}
    if len(versions)>1:raise ValidationError('Seleccione uma única versão de questionário para consolidar resultados.')
    parts=[];excluded=0
    for survey in surveys:
        survey.clean()
        if employee_ids is not None and (survey.anonymous or survey.mode=='aggregate'):excluded+=1;continue
        if survey.state=='closed' and employee_ids is None:
            if digest(survey.closure_snapshot)!=survey.closure_digest:raise ValidationError('O relatório encerrado não passou a verificação de integridade.')
            part=restore(survey.closure_snapshot);part['status']='final'
        else:part=live(survey,employee_ids)
        parts.append(part)
    schema=surveys[0].questionnaire.schema if surveys else SCHEMA
    counts={q['key']:[0]*5 for q in schema['questions']}
    for part in parts:
        for q in part['questions']:
            for i,v in enumerate(q['counts']):counts[q['key']][i]+=v
    questions,dimensions=question_metrics(schema,counts)
    result=dict(questions=questions,dimensions=dimensions,recommendation=next((q for q in questions if q['kind']=='yesno'),None),
        comments=[c for p in parts for c in p['comments']],groups=[g for p in parts for g in p['groups']],
        warnings=[w for p in parts for w in p['warnings']],excluded_anonymous_groups=excluded,
        valid_responses=sum(q['n'] for q in questions),status='final' if parts and all(p['status']=='final' for p in parts) else 'provisional')
    for key in ['received','introduced','confirmed','drafts','annulled','participants']:result[key]=sum(p[key] for p in parts)
    for key in ['physical_received','valid_forms','pending_confirmation','unentered']:
        result[key]=sum(p[key] for p in parts) if all(p[key] is not None for p in parts) else None
    result['response_rate']=Decimal(result['valid_forms'])*100/result['participants'] if result['participants'] and result['valid_forms'] is not None else None
    result['questions'],result['rating_summary']=supplementary_metrics(questions,result['confirmed'])
    result['recommendation']=next((q for q in result['questions'] if q['kind']=='yesno'),None)
    result['groups']=[]
    for part in parts:
        _,metrics=supplementary_metrics(part['questions'],part['confirmed'])
        result['groups'].extend(dict(g,rating_average=metrics['average'],rating_answers=metrics['n'],rating_positive_percent=metrics['positive_percent']) for g in part['groups'])
    return result

def event(user,action,survey,before,reason=''):
    from .models import AuditEvent
    AuditEvent.objects.create(actor=user.get_username(),action=action,detail=json.dumps(dict(survey=survey.pk,before=before,
        after=dict(revision=survey.revision,state=survey.state,physical_forms_received=survey.physical_forms_received,
        closed_at=str(survey.closed_at or ''),closure_digest=survey.closure_digest),reason=reason),ensure_ascii=False,default=str))

def set_received(user,pk,count,revision,reason=''):
    service.require(user,'change_formationsurvey')
    from .models import FormationSurvey
    from .scheduling_guard import reservation_transaction
    if type(count) is not int or not 0<=count<=100000:raise ValidationError('Número de fichas inválido.')
    with reservation_transaction():
        survey=FormationSurvey.objects.get(pk=pk);ensure_open(survey)
        if survey.revision!=revision:raise ValidationError('A avaliação mudou. Actualize a página.')
        if survey.physical_forms_received is not None and not reason.strip():raise ValidationError('Justifique a alteração do total recebido.')
        before=dict(physical_forms_received=survey.physical_forms_received,revision=survey.revision)
        survey.physical_forms_received=count;survey.revision+=1;survey.full_clean();survey.save()
        event(user,'FORMATION_SURVEY_RECEIVED',survey,before,reason);return survey

def entry_token(user,survey,pk=None,revision=0):
    return signing.dumps(dict(user=user.pk,survey=survey.pk,entry=pk,revision=revision,nonce=secrets.token_hex(24)),salt='formation-entry')

def verify_entry_token(token,user,survey,pk,revision):
    try:data=signing.loads(token,salt='formation-entry',max_age=86400)
    except signing.BadSignature:raise ValidationError('A sessão de introdução expirou. Reabra a ficha.')
    if any(data.get(k)!=v for k,v in dict(user=user.pk,survey=survey.pk,entry=pk,revision=revision).items()):raise ValidationError('Submissão inválida para esta ficha ou utilizador.')
    return digest(data['nonce'])

def closure_token(user,survey):
    return signing.dumps(dict(user=user.pk,survey=survey.pk,revision=survey.revision,fingerprint=digest(freeze(live(survey)))),salt='formation-close')

def close(user,pk,token,confirm=False,acknowledge=False,reason=''):
    service.require(user,'close_formation_survey')
    from .models import FormationSurvey
    from .scheduling_guard import reservation_transaction
    if not confirm:raise ValidationError('Confirme expressamente a conclusão.')
    with reservation_transaction():
        survey=FormationSurvey.objects.select_related('group__course','questionnaire').get(pk=pk);ensure_open(survey)
        try:data=signing.loads(token,salt='formation-close',max_age=1800)
        except signing.BadSignature:raise ValidationError('A confirmação expirou. Confira novamente.')
        snapshot=live(survey)
        if data!=dict(user=user.pk,survey=survey.pk,revision=survey.revision,fingerprint=digest(freeze(snapshot))):raise ValidationError('Os dados mudaram. Confira novamente antes de concluir.')
        if snapshot['warnings'] and (not acknowledge or not reason.strip()):raise ValidationError('Confirme e justifique as diferenças assinaladas antes de concluir.')
        survey.state='closed';survey.closed_at=timezone.now();survey.closed_by=user.get_username();survey.closure_reason=reason.strip();survey.revision+=1
        snapshot['status']='final';snapshot['groups']=[metadata(survey,progress(survey))]
        survey.closure_snapshot=freeze(snapshot);survey.closure_digest=digest(survey.closure_snapshot);survey.full_clean();survey.save()
        event(user,'FORMATION_SURVEY_CLOSED',survey,dict(revision=data['revision'],snapshot=survey.closure_snapshot),reason);return survey

def reopen(user,pk,revision,reason,confirm=False):
    service.require(user,'reopen_formation_survey')
    from .models import FormationSurvey
    from .scheduling_guard import reservation_transaction
    if not confirm or not reason.strip():raise ValidationError('Confirme e justifique a reabertura.')
    with reservation_transaction():
        survey=FormationSurvey.objects.get(pk=pk)
        if survey.state!='closed' or survey.revision!=revision:raise ValidationError('A avaliação mudou. Reabra a página.')
        before=dict(revision=survey.revision,closure_digest=survey.closure_digest,snapshot=survey.closure_snapshot,closed_at=str(survey.closed_at))
        survey.state='open';survey.revision+=1;survey.save(update_fields=['state','revision'])
        event(user,'FORMATION_SURVEY_REOPENED',survey,before,reason);return survey

def annul(user,pk,entry_pk,revision,reason,confirm=False):
    service.require(user,'annul_formation_survey')
    from .models import FormationSurvey,FormationSurveyResponse,FormationSurveyAggregate
    from .scheduling_guard import reservation_transaction
    if not confirm or not reason.strip():raise ValidationError('Confirme e justifique a anulação.')
    with reservation_transaction():
        survey=FormationSurvey.objects.get(pk=pk);ensure_open(survey)
        model=FormationSurveyResponse if survey.mode=='individual' else FormationSurveyAggregate
        obj=model.objects.get(pk=entry_pk,survey=survey)
        if obj.revision!=revision or obj.state=='void':raise ValidationError('A ficha mudou. Actualize a página.')
        before=dict(state=obj.state,revision=obj.revision,data=obj.answers if survey.mode=='individual' else obj.counts)
        obj.state='void';obj.revision+=1;obj.save(update_fields=['state','revision','updated_at'])
        survey.revision+=1;survey.save(update_fields=['revision']);service.audit(user,'FORMATION_SURVEY_ENTRY_ANNULLED',obj,before,reason);return obj
