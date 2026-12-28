# -*- coding: utf-8 -*-
"""Crea las campañas de anuncios/plan.json SIEMPRE APAGADAS (corre en GitHub, por medio de consultas.py).

No enciende ni gasta: encenderlas es un paso aparte, en el Administrador de anuncios.
Se puede repetir: lo que ya existe con el mismo nombre no se vuelve a crear.
"""
import json
import os

import publicar as motor

CARPETA = os.path.join(motor.AQUI, 'anuncios')
IMAGENES = 'https://raw.githubusercontent.com/ArturoCruzArm/foro7-shorts/main/anuncios/'  # Meta las baja de ahí: menos solicitudes


def hechos(ruta, token, campos='id,name'):
    return {x['name']: x for x in motor.graph(ruta, token, fields=campos, limit=100)['data']}


def crear(ruta, token, nombre, **datos):
    return motor.graph(ruta, token, {'name': nombre, **{
        k: v if isinstance(v, str) else json.dumps(v, ensure_ascii=False) for k, v in datos.items()}})['id']


def segmento(c):
    t = {'geo_locations': {'custom_locations': [
             {'latitude': la, 'longitude': lo, 'radius': r, 'distance_unit': 'kilometer'} for _, la, lo, r in c['zonas']],
             'location_types': ['home', 'recent']},
         'age_min': c['edad'][0], 'age_max': c['edad'][1],
         'targeting_automation': {'advantage_audience': 0}}  # respetar el segmento exacto
    if c.get('solo_mujeres'):
        t['genders'] = [2]
    return t


def creativo(plan, s, pagina, instagram):
    a = plan['carruseles'][s]
    boton = {'type': 'WHATSAPP_MESSAGE', 'value': {'app_destination': 'WHATSAPP'}}
    enlace = 'https://api.whatsapp.com/send'
    return {'name': f"carrusel {s} {plan['version']}", 'object_story_spec': {
        'page_id': pagina, 'instagram_user_id': instagram, 'link_data': {
            'message': a['texto'], 'link': enlace, 'call_to_action': boton,
            'multi_share_end_card': False, 'multi_share_optimized': False,  # portada siempre primero
            'child_attachments': [{'link': enlace, 'picture': f"{IMAGENES}{t['imagen']}?{plan['version']}",
                                   'name': t['titulo'], 'description': t['detalle'], 'call_to_action': boton}
                                  for t in a['tarjetas']]}}}


def main(token, pagina, instagram):
    with open(os.path.join(CARPETA, 'plan.json'), encoding='utf-8') as f:
        plan = json.load(f)
    cuenta, sal = plan['cuenta'], []
    camps = hechos(f'{cuenta}/campaigns', token)  # una sola consulta de cada cosa: Meta limita las solicitudes
    conjs = hechos(f'{cuenta}/adsets', token)
    ads = hechos(f'{cuenta}/ads', token, 'id,name,creative{name}')
    for c in plan['campanas']:
        paso, n = 'campaña', c['nombre']
        try:
            camp = camps[n]['id'] if n in camps else crear(
                f'{cuenta}/campaigns', token, n, objective='OUTCOME_ENGAGEMENT', status='PAUSED',
                special_ad_categories=[], is_adset_budget_sharing_enabled='false')
            paso = 'conjunto'
            conj = conjs[n]['id'] if n in conjs else crear(
                f'{cuenta}/adsets', token, n, campaign_id=camp, status='ACTIVE',
                lifetime_budget=str(plan['tope_por_campana_mxn'] * 100), billing_event='IMPRESSIONS',
                optimization_goal='CONVERSATIONS', destination_type='WHATSAPP',
                bid_strategy='LOWEST_COST_WITHOUT_CAP', promoted_object={'page_id': pagina},
                start_time=c['inicio'] + 'T00:00:00-0600', end_time=c['fin'] + 'T23:59:00-0600',
                targeting=segmento(c))
            anuncios = []
            for s in c['carruseles']:
                paso, na, cr = f'anuncio {s}', f'{n} · carrusel {s}', creativo(plan, s, pagina, instagram)
                if na not in ads:
                    anuncios.append(crear(f'{cuenta}/ads', token, na, adset_id=conj, status='ACTIVE', creative=cr))
                    continue
                if not ads[na].get('creative', {}).get('name', '').startswith(cr['name']):  # imágenes nuevas
                    motor.graph(ads[na]['id'], token, {'creative': json.dumps(cr, ensure_ascii=False)})
                anuncios.append(ads[na]['id'])
            sal.append({'nombre': n, 'campana': camp, 'conjunto': conj, 'anuncios': anuncios})
        except (motor.ErrorMeta, OSError, KeyError) as err:
            sal.append({'nombre': n, 'fallo_en': paso, 'error': str(err)})
            break  # el mismo error saldría en las demás
    return sal
