"""
Controle do Kwai no celular (uiautomator2 + adb).

O bot sempre pergunta "em que tela estou?" antes de agir:
  feed       -> barra de baixo com Início / Perfil
  galeria    -> Álbum / Selecionar
  edicao     -> botão Próximo (tela com Texto, Filtro, Stickers...)
  publicar   -> Configuração de privacidade
  privacidade-> lista de opções de privacidade
  desconhecida -> pop-up, anúncio, etc.

Segurança: o texto "Publicar" só é tocado em publicar_agora(),
e só depois de conferir legenda e privacidade.
"""
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

import uiautomator2 as u2

BASE = Path(__file__).resolve().parent
LOGS = BASE / "logs"
LOGS.mkdir(exist_ok=True)

OPCOES_PRIVADO = ["Privado", "Somente eu", "Só eu", "Apenas eu", "Particular", "Somente para mim"]
BOTOES_DESCARTAR = ["Descartar", "Sair", "Não salvar", "Excluir rascunho"]
BOTOES_FECHAR_POPUP = ["Agora não", "Pular", "Fechar", "Mais tarde", "Cancelar", "Entendi", "OK"]


def log(msg):
    linha = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    print(linha, flush=True)
    with open(LOGS / "bot.log", "a", encoding="utf-8") as f:
        f.write(linha + "\n")


class ErroBot(Exception):
    pass


class Kwai:
    def __init__(self, cfg):
        self.cfg = cfg
        self.pkg = cfg["pacote_kwai"]
        self.pasta = cfg["pasta_no_celular"]
        self.d = u2.connect()
        log(f"Celular conectado: {self.d.serial}")

    # ---------- utilidades ----------
    def foto(self, nome):
        caminho = LOGS / f"{datetime.now():%Y%m%d-%H%M%S}-{nome}.png"
        self.d.screenshot(str(caminho))
        return caminho

    def textos(self):
        root = ET.fromstring(self.d.dump_hierarchy())
        out = []
        for n in root.iter("node"):
            for chave in ("text", "content-desc"):
                v = n.attrib.get(chave, "").strip()
                if v:
                    out.append(v)
        return out

    def falhar(self, etapa):
        caminho = self.foto(f"ERRO-{etapa}")
        raise ErroBot(f"{etapa} (print: {caminho.name}; tela: {self.textos()[:30]})")

    def sh(self, cmd):
        return self.d.shell(cmd).output

    # ---------- onde estou ----------
    def tela(self):
        t = set(self.textos())
        if "Configuração de privacidade" in t and ("Adicionar local" in t or "Permitir duetos comigo" in t):
            return "publicar"
        if "Configuração de privacidade" in t and "Público" in t and any(o in t for o in OPCOES_PRIVADO):
            return "privacidade"  # tela que lista Público / Privado
        if "Próximo" in t:
            return "edicao"
        if "Selecionar" in t and ("Todos" in t or "Álbum" in t):
            return "galeria"
        if any(o in t for o in OPCOES_PRIVADO) and "Público" in t:
            return "privacidade"
        if "Início" in t and "Perfil" in t:
            return "feed"
        return "desconhecida"

    def esperar_tela(self, alvo, timeout=30):
        fim = time.time() + timeout
        while time.time() < fim:
            if self.tela() == alvo:
                return True
            time.sleep(1.5)
        return False

    def fechar_popups(self):
        for b in BOTOES_FECHAR_POPUP:
            if self.d(text=b).exists:
                self.d(text=b).click()
                time.sleep(1.5)
                return True
        return False

    def teclado_aberto(self):
        out = self.sh("dumpsys input_method | grep -i mInputShown")
        return "mInputShown=true" in out

    def fechar_teclado(self):
        if self.teclado_aberto():
            self.d.press("back")
            time.sleep(1.5)

    def ir_para_feed(self):
        """Volta ao feed sem nunca publicar. No meio de um post, o 'voltar' abre
        'Voltar para editar o vídeo?', então nesse caso reinicia o Kwai direto."""
        if self.tela() == "feed":
            return
        if self.tela() in ("galeria", "edicao", "publicar", "privacidade") or \
                self.d(textContains="Voltar para editar").exists:
            log("Saindo do post sem publicar (reiniciando o Kwai).")
        else:
            for _ in range(2):
                if not self.fechar_popups():
                    break
                if self.tela() == "feed":
                    return
        self.d.app_stop(self.pkg)
        time.sleep(2)
        self.d.app_start(self.pkg)
        if not self.esperar_tela("feed", 40):
            self.fechar_popups()
            if not self.esperar_tela("feed", 15):
                self.falhar("abrir-feed")

    # ---------- galeria do celular ----------
    def limpar_pasta_bot(self):
        self.sh(f"mkdir -p {self.pasta}")
        antigos = self.sh(f"ls {self.pasta}").split()
        self.sh(f"rm -f {self.pasta}/*")
        for nome in antigos:
            self._scan(f"{self.pasta}/{nome}")

    def _scan(self, caminho):
        self.sh(f"am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d file://{caminho}")

    def enviar_video(self, video: Path):
        self.limpar_pasta_bot()
        nome = re.sub(r"[^A-Za-z0-9_.-]", "_", video.name)
        destino = f"{self.pasta}/{nome}"
        log(f"Enviando {video.name} para o celular...")
        self.d.push(str(video), destino)
        self.sh(f"touch {destino}")  # data de agora -> fica em 1º na galeria
        self._scan(destino)
        time.sleep(4)

    def marcar_inicio_publicacao(self):
        self.sh("touch /sdcard/.botkwai_marca")

    def apagar_copias_do_kwai(self):
        """O Kwai salva uma cópia do vídeo publicado na galeria.
        Apaga qualquer vídeo criado depois da marca (fora da pasta do bot),
        para o próximo post não pegar a cópia e entrar em loop."""
        achados = self.sh(
            "find /sdcard/DCIM /sdcard/Movies /sdcard/Pictures /sdcard/Download "
            "-type f -newer /sdcard/.botkwai_marca "
            "\\( -iname '*.mp4' -o -iname '*.mov' \\) 2>/dev/null"
        ).split("\n")
        for arq in (a.strip() for a in achados):
            if arq and not arq.startswith(self.pasta):
                self.sh(f"rm -f '{arq}'")
                self._scan(arq)
                log(f"Cópia salva pelo Kwai apagada: {arq}")

    # ---------- passos do post ----------
    def abrir_criar(self):
        for _ in range(3):
            self.d.click(0.5, 0.915)  # + no meio da barra de baixo
            if self.esperar_tela("galeria", 12):
                return
            self.ir_para_feed()
        self.falhar("abrir-galeria")

    def escolher_video(self):
        if self.d(text="Vídeos").exists:
            self.d(text="Vídeos").click()  # só vídeos: fotos não atrapalham
            time.sleep(2)
        self.d.click(1 / 6, 0.22)  # 1ª miniatura = mais recente
        if not self.esperar_tela("edicao", 30):
            self.falhar("selecionar-video")

    def avancar_para_publicar(self):
        self.d(text="Próximo").click()
        if not self.esperar_tela("publicar", 90):
            self.falhar("tela-publicar")
        time.sleep(4)  # balão de aviso some sozinho

    def escrever_legenda(self, legenda):
        campo = self.d(className="android.widget.EditText")
        if not campo.wait(timeout=10):
            self.falhar("campo-legenda")
        campo.set_text(legenda)
        time.sleep(1.5)
        escrito = campo.get_text() or ""
        self.fechar_teclado()  # teclado aberto cobre a tela e rouba os toques
        if self.tela() != "publicar":
            self.falhar("depois-da-legenda")
        if legenda[:10] not in escrito:
            log(f"Aviso: o campo mostra {escrito[:60]!r}")

    def privacidade_atual(self):
        if self.tela() != "publicar":
            return None
        b = self.d(text="Configuração de privacidade").info["bounds"]
        y = (b["top"] + b["bottom"]) / 2
        for t in ["Público"] + OPCOES_PRIVADO + ["Amigos", "Seguidores"]:
            for el in self.d(text=t):
                eb = el.info["bounds"]
                if abs((eb["top"] + eb["bottom"]) / 2 - y) < 80:  # valor na mesma linha
                    return t
        return "?"

    def ajustar_privacidade(self, modo):
        atual = self.privacidade_atual()
        if modo == "publico":
            if atual != "Público":
                self.falhar(f"privacidade-esperava-publico-{atual}")
            return
        if atual in OPCOES_PRIVADO:
            return
        self.fechar_teclado()
        self.d(text="Configuração de privacidade").click()
        if not self.esperar_tela("privacidade", 10):
            self.falhar("abrir-privacidade")
        for op in OPCOES_PRIVADO:
            if self.d(text=op).exists:
                self.d(text=op).click()
                time.sleep(2)
                break
        else:
            self.falhar("opcao-privado-nao-encontrada")
        # a tela não volta sozinha: seta de voltar para a tela Publicar
        for _ in range(2):
            if self.tela() == "publicar":
                break
            self.d.press("back")
            time.sleep(2)
        if self.tela() != "publicar":
            self.falhar("voltar-da-privacidade")
        atual = self.privacidade_atual()
        log(f"Privacidade na tela Publicar: {atual}")
        if atual not in OPCOES_PRIVADO:
            self.falhar("privacidade-nao-mudou")

    def publicar_agora(self):
        botoes = [el for el in self.d(text="Publicar")]
        if not botoes:
            self.falhar("botao-publicar")
        max(botoes, key=lambda el: el.info["bounds"]["top"]).click()  # o de baixo
        time.sleep(6)
        for _ in range(36):  # até 3 min de upload
            if self.tela() == "feed" and not self.d(textMatches=r".*\d+%.*").exists:
                return
            time.sleep(5)
        log("Upload demorou mais de 3 min; seguindo mesmo assim.")

    # ---------- post completo ----------
    def postar(self, video: Path, legenda: str, ensaio=False):
        self.d.screen_on()
        self.enviar_video(video)
        log("Indo para o feed...")
        self.d.app_start(self.pkg)
        time.sleep(5)
        self.ir_para_feed()
        log("Abrindo criação...")
        self.abrir_criar()
        log("Escolhendo o vídeo...")
        self.escolher_video()
        log("Próximo...")
        self.avancar_para_publicar()
        log(f"Legenda: {legenda!r}")
        self.escrever_legenda(legenda)
        log(f"Privacidade: {self.cfg['privacidade']}")
        self.ajustar_privacidade(self.cfg["privacidade"])

        if ensaio:
            log(f"ENSAIO: tudo pronto, NÃO publiquei. Print: {self.foto('ensaio').name}")
            self.ir_para_feed()
            return
        self.marcar_inicio_publicacao()
        log("Publicando...")
        self.publicar_agora()
        time.sleep(5)
        self.apagar_copias_do_kwai()
        self.limpar_pasta_bot()
        log(f"Publicado. Print: {self.foto('publicado').name}")
