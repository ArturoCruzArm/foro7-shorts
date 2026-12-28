# -*- coding: utf-8 -*-
"""Publica el short que toca: Facebook e Instagram con la API de Meta, TikTok y Threads por medio de Zernio.

  python publicar.py              simulación: dice qué publicaría, no publica
  python publicar.py --publicar   publica de verdad
  python publicar.py --probar     solo comprueba el token y las cuentas

Lee cola.json; anota en publicados.json y errores.json. Máximo un short por red en cada ejecución.
Tras MAX_INTENTOS fallos, ese short se salta en esa red para no detener la fila.
Variables de entorno: META_TOKEN (secreto), FB_PAGE_ID, IG_USER_ID, ZERNIO_API_KEY (secreto).
Sin ZERNIO_API_KEY, TikTok y Threads esperan su turno y las otras redes siguen.
"""
import datetime as dt
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

AQUI = os.path.dirname(os.path.abspath(__file__))
COLA = os.path.join(AQUI, 'cola.json')
HECHOS = os.path.join(AQUI, 'publicados.json')
ERRORES = os.path.join(AQUI, 'errores.json')
API = 'https://graph.facebook.com/v27.0/'
ZERNIO = 'https://api.zernio.com/v2/'
MX = dt.timezone(dt.timedelta(hours=-6))  # León, sin horario de verano
MAX_INTENTOS = 3
ESPERA = 15  # segundos entre consultas de estado
# Threads se publica desde este día (AAAA-MM-DD); vacío = apagado. Los videos anteriores no van a Threads.
THREADS_DESDE = '2026-12-28'
MAX_THREADS = 500


class ErrorMeta(Exception):
    """Respuesta de error de la red (Meta o Zernio)."""


def leer(path, defecto):
    if not os.path.exists(path):
        return defecto
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def guardar(path, datos):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(datos, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def pedir(url, token, datos=None, cabeceras=None, cuerpo=None, timeout=300):
    """El token va siempre en la cabecera, nunca en la URL, para que no salga en los registros."""
    h = {'Authorization': 'OAuth ' + token, **(cabeceras or {})}
    if datos is not None:
        cuerpo = urllib.parse.urlencode(datos).encode()
    req = urllib.request.Request(url, data=cuerpo, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise ErrorMeta(f'HTTP {e.code}: {e.read().decode("utf-8", "replace")[:500]}') from None


def graph(ruta, token, datos=None, **consulta):
    q = '?' + urllib.parse.urlencode(consulta) if consulta else ''
    return pedir(API + ruta + q, token, datos)


def subir(url, token, archivo):
    with open(archivo, 'rb') as f:
        video = f.read()
    r = pedir(url, token, cuerpo=video, cabeceras={
        'offset': '0', 'file_size': str(len(video)), 'Content-Type': 'application/octet-stream'})
    if not r.get('success'):
        raise ErrorMeta(f'La subida no se completó: {r}')


def ya_salio(ruta, campo, cuando, token, texto):
    """Busca el mismo texto en lo publicado en los últimos 3 días, por si se publicó y no se anotó."""
    limite = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=3)
    for p in graph(ruta, token, fields=f'id,{campo},{cuando}', limit=15).get('data', []):
        fecha = dt.datetime.strptime(p[cuando], '%Y-%m-%dT%H:%M:%S%z')
        if fecha > limite and (p.get(campo) or '').strip() == texto.strip():
            return p['id']
    return None


def esperar_facebook(video, token):
    # Desde aquí Meta ya aceptó publicarlo: solo un error explícito cuenta como fallo.
    for _ in range(20):
        time.sleep(ESPERA)
        try:
            est = graph(video, token, fields='status').get('status', {})
        except (ErrorMeta, OSError):
            continue
        if est.get('video_status') in ('error', 'expired', 'upload_failed'):
            raise ErrorMeta(f'Facebook no pudo procesarlo: {est}')
        if est.get('publishing_phase', {}).get('publish_status') == 'published':
            break


def facebook(item, archivo, token, pagina):
    previo = ya_salio(f'{pagina}/video_reels', 'description', 'updated_time', token, item['text'])
    if previo:
        return previo
    if item.get('segundos', 0) > 90:  # la API de Reels solo acepta hasta 90 s: va como video de la página
        previo = ya_salio(f'{pagina}/videos', 'description', 'created_time', token, item['text'])
        return previo or graph(f'{pagina}/videos', token, {
            'file_url': item['url'], 'description': item['text'], 'title': item['title']})['id']
    ini = graph(f'{pagina}/video_reels', token, {'upload_phase': 'start'})
    subir(ini['upload_url'], token, archivo)
    datos = {'upload_phase': 'finish', 'video_id': ini['video_id'], 'video_state': 'PUBLISHED',
             'description': item['text'], 'title': item['title']}
    if item.get('ia'):
        datos['is_ai_generated'] = 'true'
    graph(f'{pagina}/video_reels', token, datos)
    esperar_facebook(ini['video_id'], token)
    return ini['video_id']


def subir_a_instagram(cont, archivo, token, cuenta):
    subir(cont['uri'], token, archivo)
    for _ in range(40):
        time.sleep(ESPERA)
        est = graph(cont['id'], token, fields='status_code,status')
        if est['status_code'] == 'FINISHED':
            return graph(f'{cuenta}/media_publish', token, {'creation_id': cont['id']})['id']
        if est['status_code'] in ('ERROR', 'EXPIRED'):
            raise ErrorMeta(f'Instagram no pudo procesarlo: {est}')
    raise ErrorMeta('Instagram tardó más de 10 minutos en procesar el video.')


def instagram(item, archivo, token, cuenta):
    previo = ya_salio(f'{cuenta}/media', 'caption', 'timestamp', token, item['text'])
    if previo:
        return previo
    datos = {'media_type': 'REELS', 'upload_type': 'resumable', 'caption': item['text']}
    if item.get('ia'):
        datos['is_ai_generated'] = 'true'
    cont = graph(f'{cuenta}/media', token, datos)
    return subir_a_instagram(cont, archivo, token, cuenta)


def historia_facebook(item, archivo, token, pagina):
    ini = graph(f'{pagina}/video_stories', token, {'upload_phase': 'start'})
    subir(ini['upload_url'], token, archivo)
    datos = {'upload_phase': 'finish', 'video_id': ini['video_id']}
    if item.get('ia'):
        datos['is_ai_generated'] = 'true'
    pid = graph(f'{pagina}/video_stories', token, datos).get('post_id') or ini['video_id']
    esperar_facebook(ini['video_id'], token)
    return pid


def historia_instagram(item, archivo, token, cuenta):
    datos = {'media_type': 'STORIES', 'upload_type': 'resumable'}  # las historias no llevan texto
    if item.get('ia'):
        datos['is_ai_generated'] = 'true'
    return subir_a_instagram(graph(f'{cuenta}/media', token, datos), archivo, token, cuenta)


def zernio(ruta, clave, datos=None, idem=None):
    h = {'Authorization': 'Bearer ' + clave}
    if datos is not None:
        h['Content-Type'] = 'application/json'
        h['Idempotency-Key'] = idem or str(uuid.uuid4())
    return pedir(ZERNIO + ruta, clave, cabeceras=h, cuerpo=None if datos is None else json.dumps(datos).encode())


def cuenta_zernio(clave, red):
    c = [x for x in zernio(f'accounts?platform={red}', clave)['data'] if x.get('status') == 'connected']
    if len(c) != 1:
        raise ErrorMeta(f'Zernio debe tener una sola cuenta de {red} conectada y tiene {len(c)}.')
    return c[0]


def por_zernio(red, item, archivo, clave, cuenta, opciones=None):
    sub = zernio('media/uploads', clave, {'filename': item['file'], 'contentType': 'video/mp4'})
    with open(archivo, 'rb') as f:  # dirección temporal ya firmada: no lleva la clave
        req = urllib.request.Request(sub['uploadUrl'], data=f.read(), method='PUT',
                                     headers={'Content-Type': 'video/mp4'})
    urllib.request.urlopen(req, timeout=300).close()
    url = zernio(f"media/uploads/{sub['id']}/complete", clave, {})['url']
    destino = {'platform': red, 'accountId': cuenta}
    if opciones:
        destino['platformOptions'] = opciones
    try:
        post = zernio('posts', clave, {
            'content': item['text'], 'mediaItems': [{'type': 'video', 'url': url}], 'publishNow': True,
            'platforms': [destino]})
    except ErrorMeta as err:
        if 'duplicate_content' in str(err):  # un intento anterior sí llegó a Zernio
            return 'ya-enviado'
        raise
    # Zernio ya lo recibió: solo un fallo explícito cuenta como error, para no publicarlo dos veces.
    for _ in range(20):
        time.sleep(ESPERA)
        try:
            est = zernio(f"posts/{post['id']}", clave)
        except (ErrorMeta, OSError):
            continue
        suya = next((p for p in est.get('platforms', []) if p.get('platform') == red), {})
        if 'failed' in (est.get('status'), suya.get('status')) or suya.get('status') == 'cancelled':
            raise ErrorMeta(f"{red} no lo aceptó: {suya.get('error')}")
        if suya.get('status') == 'published':
            return suya.get('platformPostUrl') or post['id']
    return post['id']


def tiktok(item, archivo, clave, cuenta):
    return por_zernio('tiktok', item, archivo, clave, cuenta,
                      {'privacyLevel': 'PUBLIC_TO_EVERYONE', 'videoMadeWithAi': bool(item.get('ia'))})


def threads(item, archivo, clave, cuenta):
    return por_zernio('threads', item, archivo, clave, cuenta)


def largo_threads(texto):
    """Threads cuenta cada emoji por sus bytes, no como un solo carácter."""
    return sum(len(c.encode()) if ord(c) > 0x2000 else 1 for c in texto)


def texto_threads(texto):
    """Versión corta: la descripción del video y cómo cotizar, sin hashtags ni avisos de otras redes."""
    cierre = '📲 Cotiza tu evento: https://invitados.org · WhatsApp 477 920 3776'
    cuerpo = []
    for parrafo in texto.split('\n\n'):
        if parrafo.startswith(('Producción audiovisual', '🙌', '⭐', '📲', '#')):
            break
        cuerpo.append(parrafo.strip())
    cuerpo = '\n\n'.join(cuerpo) or texto.split('\n')[0]
    cabe = MAX_THREADS - largo_threads('\n\n' + cierre)
    if largo_threads(cuerpo) > cabe:
        while largo_threads(cuerpo) > cabe - 3:
            cuerpo = cuerpo.rsplit(None, 1)[0] if len(cuerpo.split()) > 1 else cuerpo[:-1]
        cuerpo = cuerpo.rstrip(' .,;:') + '…'
    return cuerpo + '\n\n' + cierre


REDES = {'facebook': facebook, 'instagram': instagram, 'tiktok': tiktok, 'threads': threads,
         'historia_facebook': historia_facebook, 'historia_instagram': historia_instagram}


def redes_de(item):
    """Redes donde va este video. Meta solo acepta historias de 3 a 60 segundos."""
    corto = 3 <= item.get('segundos', 0) <= 60
    hilos = bool(THREADS_DESDE) and item['date'][:10] >= THREADS_DESDE
    return [r for r in item.get('redes', REDES)
            if (corto or not r.startswith('historia_')) and (hilos or r != 'threads')]


def para_red(item, red):
    """El elemento con el texto propio de esa red, si lo tiene."""
    texto = item.get('textos', {}).get(red)
    if texto is None:
        texto = texto_threads(item['text']) if red == 'threads' else item['text']
    return {**item, 'text': texto}


def pendiente(cola, hechos, errores, red, ahora):
    """El short más antiguo cuya hora ya llegó y que aún toca publicar en esa red."""
    for e in sorted(cola, key=lambda e: e['date']):
        fecha = dt.datetime.fromisoformat(e['date']).replace(tzinfo=MX)
        if (fecha <= ahora and red in redes_de(e) and red not in hechos.get(e['file'], {})
                and errores.get(e['file'], {}).get(red, {}).get('intentos', 0) < MAX_INTENTOS):
            return para_red(e, red)
    return None


def diagnostico(usuario, token, pagina):
    """Permisos de la clave y datos que le faltan a la página. Solo nombres: los registros son públicos."""
    try:
        p = graph('me/permissions', usuario)['data']
        print('Permisos de la clave: ' + ', '.join(sorted(x['permission'] for x in p if x['status'] == 'granted')))
    except (ErrorMeta, KeyError) as err:
        print(f'Permisos de la clave: no se pudieron leer ({err})')
    for c in ('about', 'description', 'category', 'phone', 'website', 'emails', 'single_line_address', 'hours',
              'username', 'cover', 'picture', 'whatsapp_number', 'instagram_business_account', 'is_published',
              'verification_status', 'rating_count'):
        try:
            v = graph(pagina, token, fields=c).get(c)
            visible = c in ('is_published', 'verification_status', 'rating_count', 'category')
            print(f'Página · {c}: ' + (str(v) if visible else 'sí' if v else 'FALTA'))
        except ErrorMeta as err:
            print(f'Página · {c}: no se pudo leer ({str(err)[:120]})')


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    args = sys.argv[1:]
    if set(args) - {'--publicar', '--probar'}:
        print(__doc__)
        return 2
    ahora = dt.datetime.now(MX)
    cola, hechos, errores = leer(COLA, []), leer(HECHOS, {}), leer(ERRORES, {})
    turnos = {red: pendiente(cola, hechos, errores, red, ahora) for red in REDES}
    for red, e in turnos.items():
        print(f'{red}: ' + (f"toca {e['date']} {e['title'][:60]}" if e else 'nada pendiente'))
    if not args:
        print('Simulación: no se publicó nada.')
        return 0

    token = os.environ['META_TOKEN'].strip()
    clave = os.environ.get('ZERNIO_API_KEY', '').strip()
    cuentas = {'facebook': os.environ['FB_PAGE_ID'].strip(), 'instagram': os.environ['IG_USER_ID'].strip()}
    cuentas.update(historia_facebook=cuentas['facebook'], historia_instagram=cuentas['instagram'])
    pag = graph(cuentas['facebook'], token, fields='name,access_token')
    usuario = token
    token = pag.get('access_token') or token  # token de la página, derivado del de usuario
    claves = {red: token for red in REDES} | {'tiktok': clave, 'threads': clave}
    if '--probar' in args:
        ig = graph(cuentas['instagram'], token, fields='username')
        print(f"Token correcto. Página: {pag['name']} | Instagram: {ig['username']}")
        diagnostico(usuario, token, cuentas['facebook'])
        print('TikTok: ' + (cuenta_zernio(clave, 'tiktok').get('username') or 'sin nombre' if clave else 'falta ZERNIO_API_KEY'))
        try:
            print('Threads: ' + (cuenta_zernio(clave, 'threads').get('username') or 'sin nombre' if clave else 'falta ZERNIO_API_KEY'))
        except ErrorMeta:
            print('Threads: sin conectar')
        return 0

    fallos = 0
    with tempfile.TemporaryDirectory() as tmp:
        for red, e in turnos.items():
            if not e or not claves[red]:
                continue
            archivo = os.path.join(tmp, e['file'])
            try:
                if not os.path.exists(archivo):
                    urllib.request.urlretrieve(e['url'], archivo)
                if red in ('tiktok', 'threads'):
                    cuentas[red] = cuenta_zernio(clave, red)['id']
                pid = REDES[red](e, archivo, claves[red], cuentas[red])
            except (ErrorMeta, OSError, KeyError) as err:
                n = errores.setdefault(e['file'], {}).get(red, {}).get('intentos', 0) + 1
                errores[e['file']][red] = {'intentos': n, 'error': str(err)[:500],
                                           'fecha': dt.datetime.now(MX).isoformat(timespec='seconds')}
                guardar(ERRORES, errores)
                fallos += 1  # una red que falla no detiene a la otra; se reintenta en la próxima ejecución
                print(f'{red}: ERROR {err}')
                continue
            hechos.setdefault(e['file'], {})[red] = {
                'id': pid, 'fecha': dt.datetime.now(MX).isoformat(timespec='seconds')}
            guardar(HECHOS, hechos)
            print(f'{red}: publicado ({pid})')
    return 1 if fallos else 0


if __name__ == '__main__':
    sys.exit(main())
