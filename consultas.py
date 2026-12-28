# -*- coding: utf-8 -*-
"""Lee estadísticas y comentarios, o responde un comentario. Corre en GitHub, donde están los tokens.

Los registros de GitHub son públicos: aquí nunca se imprime contenido. El resultado va a salida.json,
que el flujo cifra con llave_publica.pem; solo la PC que tiene la llave privada puede abrirlo.
Variables: META_TOKEN, FB_PAGE_ID, IG_USER_ID, QUE, y para responder RED, COMENTARIO, TEXTO.
"""
import datetime as dt
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor

import crear_campanas
import publicar as motor

CUANTOS = 40


def titulo(texto):
    return (texto or '').strip().split('\n')[0][:90]


def valores(respuesta):
    """{'views': 10, ...} a partir de la respuesta de insights de Meta."""
    r = {}
    for m in respuesta.get('data', []):
        v = m.get('values', [{}])[0].get('value', m.get('total_value', {}).get('value'))
        if isinstance(v, (int, float)):
            r[m['name']] = v
    return r


def con_detalle(lista, detalle):
    """Agrega las métricas de cada publicación; si una falla, lo anota y sigue con las demás."""
    def uno(p):
        try:
            p['metricas'] = detalle(p)
        except (motor.ErrorMeta, OSError) as err:
            p['aviso'] = str(err)[:300]
        return p
    with ThreadPoolExecutor(6) as x:
        return list(x.map(uno, lista))


def estadisticas(token, pagina, cuenta, _usuario):
    def ig():
        d = motor.graph(f'{cuenta}/media', token, limit=CUANTOS,
                        fields='id,caption,timestamp,permalink,like_count,comments_count')['data']
        lista = [{'titulo': titulo(p.get('caption')), 'fecha': p['timestamp'][:10], 'enlace': p.get('permalink'),
                  'me_gusta': p.get('like_count'), 'comentarios': p.get('comments_count'), 'id': p['id']} for p in d]
        return con_detalle(lista, lambda p: valores(motor.graph(
            f"{p['id']}/insights", token, metric='views,reach,saved,shares')))

    def fb():
        d = motor.graph(f'{pagina}/video_reels', token, limit=CUANTOS,
                        fields='id,description,created_time,permalink_url,views')['data']
        lista = [{'titulo': titulo(p.get('description')), 'fecha': p['created_time'][:10],
                  'enlace': 'https://www.facebook.com' + p.get('permalink_url', ''), 'vistas': p.get('views'),
                  'id': p['id']} for p in d]
        return con_detalle(lista, lambda p: valores(motor.graph(f"{p['id']}/video_insights", token)))
    return {'instagram': ig, 'facebook': fb}


def de_anuncios(token, usuario, campos):
    """Publicaciones de anuncios: no salen entre las normales. Las que Meta no deja leer se omiten."""
    try:
        cuentas = motor.graph('me/adaccounts', usuario, fields='id')['data']
        ids = {a.get('creative', {}).get('effective_object_story_id') for c in cuentas
               for a in motor.graph(f"{c['id']}/ads", usuario, limit=100,
                                    fields='creative{effective_object_story_id}')['data']} - {None}
    except (motor.ErrorMeta, OSError):
        return []

    def leer(i):
        try:
            return motor.graph(i, token, fields=f'message,{campos}')
        except (motor.ErrorMeta, OSError):
            return {}
    with ThreadPoolExecutor(6) as x:
        return list(x.map(leer, ids))


def comentarios(token, pagina, cuenta, usuario):
    def ig():
        d = motor.graph(f'{cuenta}/media', token, limit=CUANTOS, fields=(
            'caption,permalink,comments.limit(50){id,text,username,timestamp,replies{username,text}}'))['data']
        yo = motor.graph(cuenta, token, fields='username')['username']
        return [{'publicacion': titulo(p.get('caption')), 'enlace': p.get('permalink'), 'id': c['id'],
                 'de': c.get('username'), 'texto': c.get('text'), 'fecha': c.get('timestamp'),
                 'respondido': any(r.get('username') == yo for r in c.get('replies', {}).get('data', []))}
                for p in d for c in p.get('comments', {}).get('data', []) if c.get('username') != yo]

    def fb():
        campos = ('comments.limit(50){id,message,from,created_time,permalink_url,comments{from,message}}')
        d, sigue = [], {}
        for _ in range(6):  # los comentarios suelen llegar a publicaciones viejas: hasta 600
            r = motor.graph(f'{pagina}/published_posts', token, limit=100, fields=f'message,{campos}', **sigue)
            d += r['data']
            if not r.get('paging', {}).get('next'):
                break
            sigue = {'after': r['paging']['cursors']['after']}
        d += de_anuncios(token, usuario, campos)
        vistos = {}
        for p in d:
            for c in p.get('comments', {}).get('data', []):
                autor = c.get('from') or {}
                if autor.get('id') == pagina:
                    continue
                # el mismo comentario puede venir por el reel y por la publicación
                vistos[c['id'].split('_')[-1]] = {
                    'publicacion': titulo(p.get('description') or p.get('message')),
                    'enlace': c.get('permalink_url'), 'id': c['id'], 'de': autor.get('name'),
                    'texto': c.get('message'), 'fecha': c.get('created_time'),
                    'respondido': any((r.get('from') or {}).get('id') == pagina
                                      for r in c.get('comments', {}).get('data', []))}
        return list(vistos.values())
    return {'instagram': ig, 'facebook': fb}


def campanas(_token, _pagina, _cuenta, usuario):
    """Todas las campañas con su resultado histórico. Solo lectura: no cambia ni activa nada."""
    metricas = ('spend,impressions,reach,frequency,ctr,cpm,inline_link_clicks,actions,date_start,date_stop')

    def todo(ruta, **k):
        r = motor.graph(ruta, usuario, limit=50, **k)
        d = r['data']
        while r.get('paging', {}).get('next') and len(d) < 500:
            r = motor.graph(ruta, usuario, limit=50, after=r['paging']['cursors']['after'], **k)
            d += r['data']
        return d

    def leer(ruta, k):
        try:
            return todo(ruta, **k)
        except (motor.ErrorMeta, OSError, KeyError) as err:
            return {'aviso': str(err)[:400]}

    def ads():
        sal = []
        for c in todo('me/adaccounts', fields='id,name,currency,account_status,disable_reason,amount_spent,balance,spend_cap'):
            i, res = c['id'], {'level': 'account', 'date_preset': 'maximum', 'fields': metricas}
            partes = {
                'campanas': (f'{i}/campaigns', {'fields': 'id,name,objective,effective_status,created_time,start_time,stop_time,'
                             f'daily_budget,lifetime_budget,insights.date_preset(maximum){{{metricas}}}'}),
                'conjuntos': (f'{i}/adsets', {'fields': 'id,name,campaign_id,effective_status,optimization_goal,destination_type,'
                              'daily_budget,lifetime_budget,start_time,end_time,targeting,promoted_object,issues_info'}),
                'anuncios': (f'{i}/ads', {'fields': 'id,name,campaign_id,effective_status,issues_info,'
                             'creative{title,body,object_type,call_to_action_type},'
                             f'insights.date_preset(maximum){{{metricas}}}'}),
                'por_edad': (f'{i}/insights', {**res, 'breakdowns': 'age,gender'}),
                'por_lugar': (f'{i}/insights', {**res, 'breakdowns': 'publisher_platform,platform_position'}),
                'por_region': (f'{i}/insights', {**res, 'breakdowns': 'region'}),
                'por_mes': (f'{i}/insights', {**res, 'time_increment': 'monthly'}),
            }
            with ThreadPoolExecutor(4) as x:
                f = {n: x.submit(leer, *p) for n, p in partes.items()}
                sal.append({'cuenta': c, **{n: v.result() for n, v in f.items()}})
        return sal
    return {'anuncios': ads}


def responder(token, red, comentario, texto):
    if red not in ('facebook', 'instagram') or not re.fullmatch(r'[0-9_]+', comentario) or not texto.strip():
        raise motor.ErrorMeta('Datos no válidos para responder.')
    ruta = f"{comentario}/{'replies' if red == 'instagram' else 'comments'}"
    return {'respondido': comentario, 'id': motor.graph(ruta, token, {'message': texto})['id']}


def fotos_instagram(token, cuenta):
    """Todas las fotos publicadas en Instagram (sin videos), con su texto y enlace temporal de descarga."""
    campos = 'id,caption,media_type,media_url,permalink,timestamp,children{media_type,media_url}'
    sal, despues = [], None
    for _ in range(40):
        r = motor.graph(f'{cuenta}/media', token, fields=campos, limit=50, **({'after': despues} if despues else {}))
        for m in r['data']:
            hijos = m.pop('children', {}).get('data', []) or [m]
            urls = [h['media_url'] for h in hijos if h.get('media_type') == 'IMAGE' and h.get('media_url')]
            if urls:
                sal.append({'id': m['id'], 'texto': m.get('caption', ''), 'fecha': m['timestamp'],
                            'enlace': m.get('permalink'), 'fotos': urls})
        despues = r.get('paging', {}).get('cursors', {}).get('after') if r.get('paging', {}).get('next') else None
        if not despues:
            break
    return {'fotos': sal}


def empezar_ya(token, conjunto, tope=''):
    """Adelanta a este momento el inicio de un conjunto de anuncios que aún no empieza. No toca fin ni segmento;
    el tope de por vida solo cambia si se da uno (en pesos, máximo 400)."""
    if not re.fullmatch(r'[0-9]+', conjunto) or tope and not (tope.isdigit() and 300 <= int(tope) <= 400):
        raise motor.ErrorMeta('Conjunto no válido.')
    campos = 'name,effective_status,start_time,end_time,lifetime_budget'
    antes = motor.graph(conjunto, token, fields=campos)
    ahora = dt.datetime.now(dt.timezone.utc)
    if dt.datetime.strptime(antes['start_time'], '%Y-%m-%dT%H:%M:%S%z') <= ahora:
        raise motor.ErrorMeta('Ese conjunto ya empezó.')
    inicio = (ahora + dt.timedelta(minutes=3)).strftime('%Y-%m-%dT%H:%M:%S+0000')
    motor.graph(conjunto, token, {'start_time': inicio, **({'lifetime_budget': str(int(tope) * 100)} if tope else {})})
    return {'antes': antes, 'despues': motor.graph(conjunto, token, fields=campos)}


def main():
    e = os.environ
    pagina, cuenta, que = e['FB_PAGE_ID'].strip(), e['IG_USER_ID'].strip(), e['QUE']
    sal = {}
    try:
        usuario = e['META_TOKEN'].strip()
        token = motor.graph(pagina, usuario, fields='access_token')['access_token']
        if que == 'responder':
            sal = responder(token, e['RED'], e['COMENTARIO'], e['TEXTO'])
        elif que == 'empezar_ya':
            sal = empezar_ya(usuario, e['COMENTARIO'], e['TEXTO'].strip())
        elif que == 'fotos_instagram':
            sal = fotos_instagram(token, cuenta)
        elif que == 'crear_campanas':  # siempre apagadas
            sal = {'campanas': crear_campanas.main(usuario, pagina, cuenta)}
        else:
            for red, leer in {'estadisticas': estadisticas, 'comentarios': comentarios, 'campanas': campanas}[que](
                    token, pagina, cuenta, usuario).items():
                try:
                    sal[red] = leer()
                except (motor.ErrorMeta, OSError, KeyError) as err:  # una red que falla no oculta la otra
                    sal[red] = []
                    sal[f'error_{red}'] = str(err)[:500]
    except (motor.ErrorMeta, OSError, KeyError) as err:
        sal = {'error': str(err)[:500]}
    with open('salida.json', 'w', encoding='utf-8') as f:
        json.dump(sal, f, ensure_ascii=False)
    print('Consulta terminada.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
