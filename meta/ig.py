"""TaBarato.Mel — posta os Reels da agenda e lê os números pelo app oficial da Meta.
Uso: python meta/ig.py post casa|beleza|tech   |   python meta/ig.py numeros   |   python meta/ig.py prova AAAA-MM-DD AAAA-MM-DD
Precisa do segredo IG_TOKEN (token da API do Instagram com login do Instagram)."""
import json, os, sys, time, datetime, urllib.request, urllib.parse

TOKEN = os.environ.get("IG_TOKEN", "").strip()
# Token do login do Instagram começa com "IG"; o do login unificado/empresa (27/11) começa com "EAA".
TIPO_IG = TOKEN.startswith("IG")
API = "https://graph.instagram.com/v23.0" if TIPO_IG else "https://graph.facebook.com/v23.0"
IG_USER_ID = os.environ.get("IG_USER_ID", "17841434513659276")  # @tabaratomel
AGENDA = "envio/postar/musica/agenda.json"
LOG = "meta/postados.json"
BRT = datetime.timezone(datetime.timedelta(hours=-3))


def call(path, params=None, post=False):
    params = dict(params or {}, access_token=TOKEN)
    data = urllib.parse.urlencode(params)
    url = path if path.startswith("http") else f"{API}/{path}"
    req = urllib.request.Request(url, data=data.encode() if post else None) if post else urllib.request.Request(f"{url}?{data}")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise SystemExit(f"Erro da Meta em {path}: {e.read().decode()[:500]}")


def ler(p, padrao):
    try:
        return json.load(open(p, encoding="utf-8"))
    except FileNotFoundError:
        return padrao


def salvar(p, obj):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    json.dump(obj, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def quem(campos="username"):
    """Devolve {'user_id','username',...} da conta, para os 2 tipos de token."""
    if TIPO_IG:
        return call("me", {"fields": "user_id," + campos})
    r = call(IG_USER_ID, {"fields": campos})
    r["user_id"] = IG_USER_ID
    return r


def esperar(cid, nome):
    for _ in range(60):
        st = call(cid, {"fields": "status_code,status"})
        if st.get("status_code") == "FINISHED":
            return cid
        if st.get("status_code") == "ERROR":
            raise SystemExit(f"Meta recusou {nome}: {st}")
        time.sleep(10)
    raise SystemExit(f"Meta demorou demais para preparar {nome}")


def montar(uid, x):
    """Cria o contêiner pronto para publicar. tipo: reel (padrão) | carrossel (até 10 itens, jpg/mp4) | story (jpg ou mp4)."""
    tipo = x.get("tipo", "reel")
    if tipo == "carrossel":
        filhos = []
        for u in x["itens"][:10]:
            p = {"is_carousel_item": "true"}
            p.update({"media_type": "VIDEO", "video_url": u} if u.endswith(".mp4") else {"image_url": u})
            filhos.append(esperar(call(f"{uid}/media", p, post=True)["id"], u))
        p = {"media_type": "CAROUSEL", "children": ",".join(filhos), "caption": x["legenda"]}
    elif tipo == "story":
        u = x["video_url"]
        p = {"media_type": "STORIES"}
        p.update({"video_url": u} if u.endswith(".mp4") else {"image_url": u})
    else:
        p = {"media_type": "REELS", "video_url": x["video_url"], "caption": x["legenda"], "share_to_feed": "true"}
        if x.get("cover_url"):
            p["cover_url"] = x["cover_url"]
    return esperar(call(f"{uid}/media", p, post=True)["id"], x["video_url"])


def prova(de, ate):
    """Monta os contêineres de carrossel e story entre as datas SEM publicar (só confere se a Meta aceita)."""
    uid = quem("username")["user_id"]
    for x in ler(AGENDA, []):
        if de <= x.get("data", "") <= ate and x.get("tipo", "reel") != "reel":
            print("OK (não publicado):", x["data"], x["tipo"], montar(uid, x))


def postar(tema):
    agora = datetime.datetime.now(BRT)
    hoje = agora.date().isoformat()
    ontem = (agora.date() - datetime.timedelta(days=1)).isoformat()
    log = ler(LOG, [])
    feitos = {x["video_url"] for x in log}
    # O GitHub atrasa rodadas agendadas (já chegou a 13 h). Por isso:
    # - o de ontem que ficou para trás sai primeiro (recuperação);
    # - o de hoje só sai a partir de 30 min antes do horário do tema;
    # - 1 Reel por rodada (as rodadas reserva pegam o que faltar).
    hora_tema = {"casa": 9.5, "beleza": 13.5, "tech": 19.5}.get(tema, 0)
    hoje_liberado = agora.hour + agora.minute / 60 >= hora_tema - 0.5
    itens = sorted([x for x in ler(AGENDA, [])
                    if x.get("tema", "casa") == tema and x.get("conta", "tabaratomel") == "tabaratomel"
                    and (x.get("data") == ontem or (x.get("data") == hoje and hoje_liberado))
                    and x["video_url"] not in feitos], key=lambda x: x["data"])[:1]
    if not itens:
        print(f"Nada pendente na agenda para {hoje} ({tema}).")
        return
    eu = quem("username")
    uid = eu["user_id"]
    for x in itens:
        if x["video_url"] in feitos:
            print("Já postado:", x["video_url"]); continue
        cid = montar(uid, x)
        mid = call(f"{uid}/media_publish", {"creation_id": cid}, post=True)["id"]
        log.append({"data": hoje, "tema": tema, "video_url": x["video_url"], "media_id": mid, "conta": eu["username"]})
        salvar(LOG, log)
        print(f"Postado {tema} {hoje}: {mid}")


def numeros():
    eu = quem("username,followers_count,media_count")
    hoje = datetime.datetime.now(BRT).date()
    desde = hoje - datetime.timedelta(days=7)
    reels, url, p = [], f"{eu['user_id']}/media", {"fields": "id,caption,media_product_type,timestamp,permalink,comments_count,like_count", "limit": 50}
    while url:
        r = call(url, p); p = {}
        parar = False
        for m in r.get("data", []):
            d = datetime.datetime.fromisoformat(m["timestamp"].replace("+0000", "+00:00")).astimezone(BRT).date()
            if d < desde:
                parar = True; break
            if m.get("media_product_type") == "REELS":
                try:
                    ins = call(f"{m['id']}/insights", {"metric": "views,reach,saved,comments,shares,ig_reels_avg_watch_time"})
                    m["numeros"] = {i["name"]: i["values"][0]["value"] for i in ins.get("data", [])}
                except SystemExit as e:
                    # sem permissão de insights no app: guarda só curtidas e comentários
                    m["numeros"] = {"sem_insights": str(e)[:200]}
                m["data"] = d.isoformat()
                reels.append(m)
        url = None if parar else r.get("paging", {}).get("next")
    ant = ler("meta/seguidores.json", {})
    salvar("meta/seguidores.json", dict(ant, **{hoje.isoformat(): eu.get("followers_count")}))
    out = {"conta": eu["username"], "de": desde.isoformat(), "ate": hoje.isoformat(),
           "seguidores_hoje": eu.get("followers_count"), "seguidores_antes": ant, "reels": reels}
    salvar(f"meta/numeros/{hoje.isoformat()}.json", out)
    # renova o token (vale 60 dias; renovar toda semana mantém vivo)
    if TIPO_IG:
      try:
        call("https://graph.instagram.com/refresh_access_token", {"grant_type": "ig_refresh_token"})
      except SystemExit as e:
        print("Aviso: não renovou o token:", e)
    print(f"{len(reels)} Reels salvos em meta/numeros/{hoje.isoformat()}.json")


if __name__ == "__main__":
    if not TOKEN:
        print("Sem IG_TOKEN ainda: falta a Sara autorizar o app da Meta. Nada feito."); sys.exit(0)
    if sys.argv[1] == "teste":
        eu = quem("username,followers_count,media_count")
        print(f"Chave OK: @{eu['username']} · {eu.get('followers_count')} seguidores · {eu.get('media_count')} posts · tipo {'IG' if TIPO_IG else 'empresa'}")
    elif sys.argv[1] == "prova":
        prova(sys.argv[2], sys.argv[3])
    elif sys.argv[1] == "post":
        postar(sys.argv[2])
    else:
        numeros()
