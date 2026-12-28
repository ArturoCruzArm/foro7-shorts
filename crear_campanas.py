# -*- coding: utf-8 -*-
"""Crea las campañas de anuncios/plan.json SIEMPRE APAGADAS (corre en GitHub, por medio de consultas.py).

No enciende ni gasta: encenderlas es un paso aparte, en el Administrador de anuncios.
Se puede repetir: lo que ya existe con el mismo nombre no se vuelve a crear.
"""
import base64
import json
import os

import publicar as motor

CARPETA = os.path.join(motor.AQUI, 'anuncios')


def buscar(ruta, token, nombre, **k):
    for x in motor.graph(ruta, token, fields='id,name', limit=100, **k)['data']:
        if x['name'] == nombre:
            return x['id']
    return None


def crear(ruta, token, donde, nombre, **datos):
    """`donde` es el objeto que se consulta para no duplicar."""
    previo = buscar(f'{donde}/{ruta.split("/")[-1]}', token, nombre)
    if previo:
        return previo
    return motor.graph(ruta, token, {'name': nombre, **{
        k: v if isinstance(v, str) else json.dumps(v, ensure_ascii=False) for k, v in datos.items()}})['id']


def imagen(cuenta, token, archivo):
    with open(os.path.join(CARPETA, archivo), 'rb') as f:
        r = motor.graph(f'{cuenta}/adimages', token, {'bytes': base64.b64encode(f.read()).decode()})
    return next(iter(r['images'].values()))['hash']


def segmento(c):
    t = {'geo_locations': {'custom_locations': [
             {'latitude': la, 'longitude': lo, 'radius': r, 'distance_unit': 'kilometer'} for _, la, lo, r in c['zonas']],
             'location_types': ['home', 'recent']},
         'age_min': c['edad'][0], 'age_max': c['edad'][1],
         'targeting_automation': {'advantage_audience': 0}}  # respetar el segmento exacto
    if c.get('solo_mujeres'):
        t['genders'] = [2]
    return t


def main(token, pagina, instagram):
    with open(os.path.join(CARPETA, 'plan.json'), encoding='utf-8') as f:
        plan = json.load(f)
    cuenta, sal, hashes = plan['cuenta'], [], {}
    for c in plan['campanas']:
        paso = 'campaña'
        try:
            camp = crear(f'{cuenta}/campaigns', token, cuenta, c['nombre'], objective='OUTCOME_ENGAGEMENT',
                         status='PAUSED', special_ad_categories=[], is_adset_budget_sharing_enabled='false')
            paso = 'conjunto'
            conj = crear(f'{cuenta}/adsets', token, camp, c['nombre'], campaign_id=camp, status='ACTIVE',
                         lifetime_budget=str(plan['tope_por_campana_mxn'] * 100), billing_event='IMPRESSIONS',
                         optimization_goal='CONVERSATIONS', destination_type='WHATSAPP',
                         bid_strategy='LOWEST_COST_WITHOUT_CAP', promoted_object={'page_id': pagina},
                         start_time=c['inicio'] + 'T00:00:00-0600', end_time=c['fin'] + 'T23:59:00-0600',
                         targeting=segmento(c))
            anuncios = []
            for s in c['carruseles']:
                paso = f'anuncio {s}'
                a = plan['carruseles'][s]
                for t in a['tarjetas']:
                    if t['imagen'] not in hashes:
                        hashes[t['imagen']] = imagen(cuenta, token, t['imagen'])
                boton = {'type': 'WHATSAPP_MESSAGE', 'value': {'app_destination': 'WHATSAPP'}}
                enlace = 'https://api.whatsapp.com/send'
                historia = {'page_id': pagina, 'instagram_user_id': instagram, 'link_data': {
                    'message': a['texto'], 'link': enlace, 'call_to_action': boton,
                    'multi_share_end_card': False, 'multi_share_optimized': False,  # portada siempre primero
                    'child_attachments': [{'link': enlace, 'image_hash': hashes[t['imagen']], 'name': t['titulo'],
                                           'description': t['detalle'], 'call_to_action': boton} for t in a['tarjetas']]}}
                nombre = f"{c['nombre']} · carrusel {s}"
                anuncios.append(buscar(f'{conj}/ads', token, nombre) or crear(
                    f'{cuenta}/ads', token, conj, nombre, adset_id=conj, status='ACTIVE',
                    creative={'object_story_spec': historia}))
            sal.append({'nombre': c['nombre'], 'campana': camp, 'conjunto': conj, 'anuncios': anuncios})
        except (motor.ErrorMeta, OSError, KeyError) as err:
            sal.append({'nombre': c['nombre'], 'fallo_en': paso, 'error': str(err)})
            break  # el mismo error saldría en las demás
    return sal
