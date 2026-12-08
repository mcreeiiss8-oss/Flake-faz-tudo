import asyncio
import datetime
import json
import os
import threading
import discord
from discord import app_commands
from discord.ext import commands
from flask import Flask

web_app = Flask(__name__)


@web_app.route("/")
def home():
  return "Flack Faz Tudo online!", 200


def iniciar_web():
  port = int(os.environ.get("PORT", 10000))
  web_app.run(host="0.0.0.0", port=port)


threading.Thread(target=iniciar_web, daemon=True).start()

intents = discord.Intents.all()
bot = commands.Bot(command_prefix="!", intents=intents)

GUILD_ID = 1573901180491407485
DATA_FILE = "flack_config.json"

DEFAULT_CONFIG = {
    "pix_chave": "Configure com /set_pix",
    "pix_titular": "Organizacao Oficial",
    "pix_banco": "Pix Copia e Cola / Chave",
    "log_channel_id": None,
    "tabela_valores": {
        "1x1": "R$ 5,00 (Taxa 10%)",
        "2x2": "R$ 10,00 (Taxa 10%)",
        "3x3": "R$ 15,00 (Taxa 10%)",
        "4x4": "R$ 20,00 (Taxa 10%)",
    },
}


def load_config() -> dict:
  if os.path.exists(DATA_FILE):
    try:
      with open(DATA_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
        merged = {**DEFAULT_CONFIG, **data}
        merged["tabela_valores"] = {
            **DEFAULT_CONFIG["tabela_valores"],
            **data.get("tabela_valores", {}),
        }
        return merged
    except Exception:
      pass
  return json.loads(json.dumps(DEFAULT_CONFIG))


def save_config(cfg: dict):
  with open(DATA_FILE, "w", encoding="utf-8") as f:
    json.dump(cfg, f, indent=2, ensure_ascii=False)


config_data = load_config()
filas_ativas: dict[str, list[int]] = {}


def emb_base(
    titulo: str,
    descricao: str,
    cor: discord.Color = discord.Color.from_rgb(120, 40, 220),
    topo: str = "FLACK FAZ TUDO • SISTEMA COMPLETO",
) -> discord.Embed:
  e = discord.Embed(
      title=titulo,
      description=descricao,
      color=cor,
      timestamp=datetime.datetime.now(datetime.timezone.utc),
  )
  e.set_author(name=topo)
  e.set_footer(text="Flack Faz Tudo • Automacao de Apostados & Org")
  return e


async def enviar_log(
    guild: discord.Guild,
    titulo: str,
    descricao: str,
    cor: discord.Color = discord.Color.orange(),
):
  cid = config_data.get("log_channel_id")
  if not cid:
    return
  canal = guild.get_channel(int(cid))
  if isinstance(canal, discord.TextChannel):
    try:
      await canal.send(
          embed=emb_base(titulo, descricao, cor=cor, topo="FLACK LOGS")
      )
    except Exception:
      pass


def formatar_tabela_valores() -> str:
  tv = config_data["tabela_valores"]
  return (
      "```text\n"
      "MODO | VALOR BASE / REFERENCIA\n"
      "-----+--------------------------\n"
      f"1x1  | {tv['1x1']}\n"
      f"2x2  | {tv['2x2']}\n"
      f"3x3  | {tv['3x3']}\n"
      f"4x4  | {tv['4x4']}\n"
      "```"
  )


def formatar_pix_box() -> str:
  return (
      f"**Chave Pix:** `{config_data['pix_chave']}`\n"
      f"**Titular:** `{config_data['pix_titular']}`\n"
      f"**Info:** `{config_data['pix_banco']}`"
  )


async def sincronizar_comandos(guild_id: int | None = GUILD_ID) -> int:
  if guild_id:
    guild = discord.Object(id=guild_id)
    bot.tree.copy_global_to(guild=guild)
    synced = await bot.tree.sync(guild=guild)
    return len(synced)
  synced = await bot.tree.sync()
  return len(synced)


class TicketAcoesView(discord.ui.View):

  def __init__(self):
    super().__init__(timeout=None)

  @discord.ui.button(
      label="Assumir",
      style=discord.ButtonStyle.success,
      custom_id="flack_v3_assumir",
  )
  async def assumir(
      self, interaction: discord.Interaction, button: discord.ui.Button
  ):
    if not interaction.user.guild_permissions.manage_channels:
      await interaction.response.send_message(
          "Apenas staff pode assumir.", ephemeral=True
      )
      return
    button.disabled = True
    button.label = f"Assumido: {interaction.user.display_name[:18]}"
    await interaction.response.edit_message(view=self)
    await interaction.channel.send(
        embed=emb_base(
            "Atendimento Assumido",
            f"Responsavel: {interaction.user.mention}",
            cor=discord.Color.green(),
        )
    )

  @discord.ui.button(
      label="Ver Pix",
      style=discord.ButtonStyle.secondary,
      custom_id="flack_v3_ver_pix",
  )
  async def ver_pix(
      self, interaction: discord.Interaction, button: discord.ui.Button
  ):
    await interaction.response.send_message(
        embed=emb_base(
            "Dados para Pagamento / Pix",
            formatar_pix_box(),
            cor=discord.Color.teal(),
        ),
        ephemeral=True,
    )

  @discord.ui.button(
      label="Fechar Ticket",
      style=discord.ButtonStyle.danger,
      custom_id="flack_v3_fechar",
  )
  async def fechar(
      self, interaction: discord.Interaction, button: discord.ui.Button
  ):
    await interaction.response.send_message("Fechando ticket...")
    await enviar_log(
        interaction.guild,
        "Ticket Fechado",
        f"Canal: `#{interaction.channel.name}` por {interaction.user.mention}",
        cor=discord.Color.red(),
    )
    await interaction.channel.delete()


class PainelTicketView(discord.ui.View):

  def __init__(self):
    super().__init__(timeout=None)

  async def abrir_ticket(
      self, interaction: discord.Interaction, tipo: str, cor: discord.Color
  ):
    guild = interaction.guild
    user = interaction.user
    nome = f"{tipo}-{user.name}".lower().replace(" ", "-")[:90]
    existente = discord.utils.get(guild.text_channels, name=nome)
    if existente:
      await interaction.response.send_message(
          f"Voce ja tem um ticket aberto em {existente.mention}.", ephemeral=True
      )
      return

    overwrites = {
        guild.default_role: discord.PermissionOverwrite(view_channel=False),
        user: discord.PermissionOverwrite(
            view_channel=True, send_messages=True, attach_files=True
        ),
        guild.me: discord.PermissionOverwrite(
            view_channel=True, send_messages=True, manage_channels=True
        ),
    }
    for r in guild.roles:
      if r.permissions.manage_channels:
        overwrites[r] = discord.PermissionOverwrite(
            view_channel=True, send_messages=True
        )

    canal = await guild.create_text_channel(name=nome, overwrites=overwrites)
    await canal.send(
        content=user.mention,
        embed=emb_base(
            f"Ticket • {tipo.upper()}",
            (
                f"Ola {user.mention}, seu ticket foi criado.\n"
                "Envie detalhes, prints ou comprovantes aqui.\n\n"
                f"{formatar_pix_box()}"
            ),
            cor=cor,
        ),
        view=TicketAcoesView(),
    )
    await enviar_log(
        guild,
        "Ticket Criado",
        f"Usuario: {user.mention} | Tipo: `{tipo}` | Canal: {canal.mention}",
        cor=cor,
    )
    await interaction.response.send_message(
        f"Ticket aberto em {canal.mention}", ephemeral=True
    )

  @discord.ui.button(
      label="Suporte",
      style=discord.ButtonStyle.primary,
      custom_id="flack_v3_tk_sup",
  )
  async def tk_sup(
      self, interaction: discord.Interaction, button: discord.ui.Button
  ):
    await self.abrir_ticket(interaction, "suporte", discord.Color.blurple())

  @discord.ui.button(
      label="Reembolso",
      style=discord.ButtonStyle.success,
      custom_id="flack_v3_tk_reemb",
  )
  async def tk_reemb(
      self, interaction: discord.Interaction, button: discord.ui.Button
  ):
    await self.abrir_ticket(interaction, "reembolso", discord.Color.green())

  @discord.ui.button(
      label="Analise / Denuncia",
      style=discord.ButtonStyle.danger,
      custom_id="flack_v3_tk_den",
  )
  async def tk_den(
      self, interaction: discord.Interaction, button: discord.ui.Button
  ):
    await self.abrir_ticket(interaction, "analise", discord.Color.red())


class FilaView(discord.ui.View):

  def __init__(self, chave: str, limite: int):
    super().__init__(timeout=None)
    self.chave = chave
    self.limite = limite
    filas_ativas.setdefault(self.chave, [])

  def embed_fila(self) -> discord.Embed:
    lista = filas_ativas.get(self.chave, [])
    jogadores = (
        "\n".join(f"`{i+1}.` <@{uid}>" for i, uid in enumerate(lista))
        if lista
        else "*Fila vazia — clique em Entrar*"
    )
    modo_upper = self.chave.split("-")[0].upper()
    valor_ref = config_data["tabela_valores"].get(modo_upper, "Consultar tabela")
    return emb_base(
        f"FILA • {self.chave.upper()}",
        (
            f"**Jogadores:** `{len(lista)}/{self.limite}`\n"
            f"**Referencia:** `{valor_ref}`\n\n"
            f"{jogadores}"
        ),
        cor=discord.Color.from_rgb(0, 200, 130),
    )

  @discord.ui.button(
      label="Entrar",
      style=discord.ButtonStyle.success,
      custom_id="flack_v3_fila_entrar",
  )
  async def entrar(
      self, interaction: discord.Interaction, button: discord.ui.Button
  ):
    lista = filas_ativas.setdefault(self.chave, [])
    uid = interaction.user.id
    if uid in lista:
      await interaction.response.send_message(
          "Voce ja esta nessa fila.", ephemeral=True
      )
      return
    if len(lista) >= self.limite:
      await interaction.response.send_message(
          "Fila cheia no momento.", ephemeral=True
      )
      return

    lista.append(uid)
    await interaction.response.edit_message(embed=self.embed_fila(), view=self)

    if len(lista) == self.limite:
      mencoes = " ".join(f"<@{x}>" for x in lista)
      await interaction.channel.send(
          embed=emb_base(
              f"FILA FECHADA • {self.chave.upper()}",
              (
                  f"{mencoes}\n\n"
                  "Fila completa! Aguardem o mediador para iniciar.\n"
                  f"{formatar_pix_box()}"
              ),
              cor=discord.Color.gold(),
          )
      )
      await enviar_log(
          interaction.guild,
          "Fila Fechada",
          f"Fila `{self.chave}` completa: {mencoes}",
          cor=discord.Color.gold(),
      )
      filas_ativas[self.chave] = []
      await interaction.message.edit(embed=self.embed_fila(), view=self)

  @discord.ui.button(
      label="Sair",
      style=discord.ButtonStyle.secondary,
      custom_id="flack_v3_fila_sair",
  )
  async def sair(
      self, interaction: discord.Interaction, button: discord.ui.Button
  ):
    lista = filas_ativas.setdefault(self.chave, [])
    uid = interaction.user.id
    if uid not in lista:
      await interaction.response.send_message(
          "Voce nao esta nessa fila.", ephemeral=True
      )
      return
    lista.remove(uid)
    await interaction.response.edit_message(embed=self.embed_fila(), view=self)


class AnaliseStatusView(discord.ui.View):

  def __init__(self):
    super().__init__(timeout=None)

  @discord.ui.button(
      label="Aprovado",
      style=discord.ButtonStyle.success,
      custom_id="flack_v3_an_ok",
  )
  async def ok(
      self, interaction: discord.Interaction, button: discord.ui.Button
  ):
    await interaction.response.send_message(
        f"Status marcado como **APROVADO** por {interaction.user.mention}."
    )

  @discord.ui.button(
      label="Suspeito",
      style=discord.ButtonStyle.primary,
      custom_id="flack_v3_an_susp",
  )
  async def susp(
      self, interaction: discord.Interaction, button: discord.ui.Button
  ):
    await interaction.response.send_message(
        f"Status marcado como **SUSPEITO** por {interaction.user.mention}."
    )

  @discord.ui.button(
      label="Blacklist",
      style=discord.ButtonStyle.danger,
      custom_id="flack_v3_an_bl",
  )
  async def bl(
      self, interaction: discord.Interaction, button: discord.ui.Button
  ):
    await interaction.response.send_message(
        f"Status marcado como **BLACKLIST** por {interaction.user.mention}."
    )


@bot.event
async def on_ready():
  bot.add_view(PainelTicketView())
  bot.add_view(TicketAcoesView())
  bot.add_view(AnaliseStatusView())
  print(f"Flack Faz Tudo online como {bot.user}")
  await bot.change_presence(
      activity=discord.Game(name="Flack Faz Tudo | /configurar_tudo")
  )
  try:
    qtd = await sincronizar_comandos(GUILD_ID)
    print(f"Sincronizacao inicial concluida: {qtd} comando(s).")
  except Exception as e:
    print(f"Aviso na sincronizacao inicial: {e}")


@bot.command(name="sync")
@commands.has_permissions(administrator=True)
async def sync_cmd(ctx: commands.Context, escopo: str = "guild"):
  msg = await ctx.send("Sincronizando comandos do Flack Faz Tudo...")
  try:
    if escopo.lower() == "global":
      qtd = await sincronizar_comandos(None)
      await msg.edit(
          content=f"Pronto! `{qtd}` comando(s) sincronizado(s) globalmente."
      )
    else:
      alvo_id = ctx.guild.id if ctx.guild else GUILD_ID
      qtd = await sincronizar_comandos(alvo_id)
      await msg.edit(
          content=f"Pronto! `{qtd}` comando(s) sincronizado(s) neste servidor."
      )
  except Exception as e:
    await msg.edit(content=f"Erro ao sincronizar: `{e}`")


@bot.tree.command(
    name="configurar_tudo",
    description="Cria a estrutura completa do servidor, tabelas, pix e paineis",
)
@app_commands.checks.has_permissions(administrator=True)
async def configurar_tudo(interaction: discord.Interaction):
  await interaction.response.defer(thinking=True)
  guild = interaction.guild
  if not guild:
    await interaction.followup.send("Use este comando dentro de um servidor.")
    return

  criados = 0

  async def get_or_cat(nome: str) -> discord.CategoryChannel:
    nonlocal criados
    existente = discord.utils.get(guild.categories, name=nome)
    if existente:
      return existente
    criados += 1
    await asyncio.sleep(0.25)
    return await guild.create_category(name=nome)

  async def get_or_txt(
      cat: discord.CategoryChannel, nome: str
  ) -> discord.TextChannel:
    nonlocal criados
    existente = discord.utils.get(guild.text_channels, name=nome)
    if existente:
      return existente
    criados += 1
    await asyncio.sleep(0.25)
    return await guild.create_text_channel(name=nome, category=cat)

  async def get_or_vc(
      cat: discord.CategoryChannel, nome: str
  ) -> discord.VoiceChannel:
    nonlocal criados
    existente = discord.utils.get(guild.voice_channels, name=nome)
    if existente:
      return existente
    criados += 1
    await asyncio.sleep(0.25)
    return await guild.create_voice_channel(name=nome, category=cat)

  try:
    cat_apostas = await get_or_cat("APOSTAS & INFO")
    await get_or_txt(cat_apostas, "apostas")
    c_bancos = await get_or_txt(cat_apostas, "bancos")
    c_como_jogar = await get_or_txt(cat_apostas, "como-jogar")
    c_valores = await get_or_txt(cat_apostas, "valores")
    await get_or_vc(cat_apostas, "Call dono")

    await c_valores.send(
        embed=emb_base(
            "TABELA DE VALORES E REFERENCIAS",
            formatar_tabela_valores(),
            cor=discord.Color.gold(),
        )
    )
    await c_bancos.send(
        embed=emb_base(
            "BANCOS E CHAVE PIX OFICIAL",
            formatar_pix_box(),
            cor=discord.Color.teal(),
        )
    )
    await c_como_jogar.send(
        embed=emb_base(
            "COMO JOGAR OS APOSTADOS",
            (
                "1. Escolha a modalidade (**1x1**, **2x2**, **3x3** ou **4x4**) e plataforma (**Mobile**, **Emulador** ou **Misto**).\n"
                "2. Entre na fila e aguarde completar.\n"
                "3. Siga as instrucoes do mediador, envie o Pix quando solicitado e respeite as regras."
            ),
            cor=discord.Color.blurple(),
        )
    )

    cat_regras = await get_or_cat("REGRAS GERAIS")
    c_regras = await get_or_txt(cat_regras, "regras")
    c_regras_x1 = await get_or_txt(cat_regras, "regras-x1")
    await c_regras.send(
        embed=emb_base(
            "REGRAS GERAIS DO SERVIDOR",
            (
                "• Respeito obrigatorio entre jogadores, mediadores, analistas e staff.\n"
                "• Proibido flood, spam, divulgacao sem permissao ou fraude no Pix.\n"
                "• Decisao da mediacao e analise deve ser respeitada."
            ),
            cor=discord.Color.red(),
        )
    )
    await c_regras_x1.send(
        embed=emb_base(
            "REGRAS DE X1 / APOSTADOS",
            (
                "• Combinacoes e regras da sala devem ser confirmadas antes do inicio.\n"
                "• Em caso de suspeita, chame a analise imediatamente.\n"
                "• Tentativa de golpe ou desistencia apos inicio gera punicao/blacklist."
            ),
            cor=discord.Color.orange(),
        )
    )

    cat_eventos = await get_or_cat("EVENTOS")
    await get_or_txt(cat_eventos, "regras-eventos")
    await get_or_txt(cat_eventos, "pagamentos")

    cat_ranking = await get_or_cat("RANKING")
    await get_or_txt(cat_ranking, "loja-coins")
    await get_or_txt(cat_ranking, "ranking")

    cat_med = await get_or_cat("MEDIACAO")
    await get_or_txt(cat_med, "regras-mediador")
    await get_or_txt(cat_med, "fila-mediadores")
    await get_or_txt(cat_med, "mediadores")
    await get_or_vc(cat_med, "Call mediador")
    await get_or_vc(cat_med, "CALL REUNIAO")

    cat_an = await get_or_cat("ANALISE")
    await get_or_txt(cat_an, "regras-analise")
    await get_or_txt(cat_an, "exposed")
    await get_or_txt(cat_an, "blacklist")
    await get_or_vc(cat_an, "Call analista")

    cat_rec = await get_or_cat("RECRUTAMENTO")
    for nome_rec in [
        "seja-adm",
        "seja-aux",
        "seja-analista",
        "seja-influencer",
    ]:
      await get_or_txt(cat_rec, nome_rec)

    cat_inv = await get_or_cat("INVITES")
    await get_or_txt(cat_inv, "regras-invites")
    await get_or_txt(cat_inv, "invites")

    cat_sup = await get_or_cat("SUPORTE")
    c_ticket = await get_or_txt(cat_sup, "ticket")
    await get_or_txt(cat_sup, "suporte")
    await get_or_txt(cat_sup, "reembolso")
    await get_or_vc(cat_sup, "Call SUP")

    await c_ticket.send(
        embed=emb_base(
            "CENTRAL DE TICKETS",
            "Abra um ticket abaixo para suporte, reembolso ou analise/denuncia.",
            cor=discord.Color.blurple(),
        ),
        view=PainelTicketView(),
    )

    for plat_nome, sufixo in [
        ("MOBILE", "mobile"),
        ("EMU", "emu"),
        ("MISTO", "misto"),
    ]:
      cat_f = await get_or_cat(plat_nome)
      modos = [("1x1", 2), ("2x2", 4), ("3x3", 6), ("4x4", 8)]
      if sufixo == "misto":
        modos = [("2x2", 4), ("3x3", 6), ("4x4", 8)]
      for modo, lim in modos:
        ch = await get_or_txt(cat_f, f"{modo}-{sufixo}")
        chave = f"{modo}-{sufixo}"
        fv = FilaView(chave=chave, limite=lim)
        await ch.send(embed=fv.embed_fila(), view=fv)

    cat_logs = await get_or_cat("LOGS DE CONTROLE")
    c_log_geral = await get_or_txt(cat_logs, "log-geral")
    await get_or_txt(cat_logs, "log-filas")
    await get_or_txt(cat_logs, "log-ticket")
    await get_or_txt(cat_logs, "log-black")

    config_data["log_channel_id"] = c_log_geral.id
    save_config(config_data)

    await interaction.followup.send(
        embed=emb_base(
            "CONFIGURACAO CONCLUIDA!",
            (
                f"Estrutura e paineis configurados com sucesso (`{criados}` novos itens criados).\n"
                f"Canal de logs definido em {c_log_geral.mention}."
            ),
            cor=discord.Color.green(),
        )
    )
  except discord.Forbidden:
    await interaction.followup.send(
        "Sem permissao suficiente para criar categorias/canais. Verifique se o cargo do Flack tem **Administrador** e esta acima dos canais."
    )
  except Exception as e:
    await interaction.followup.send(f"Erro durante a configuracao: `{e}`")


@bot.tree.command(
    name="set_pix",
    description="Configura a chave Pix, titular e observacao exibidos no servidor",
)
@app_commands.checks.has_permissions(administrator=True)
async def set_pix(
    interaction: discord.Interaction,
    chave: str,
    titular: str = "Organizacao Oficial",
    info: str = "Envie o comprovante no ticket ou fila",
):
  config_data["pix_chave"] = chave
  config_data["pix_titular"] = titular
  config_data["pix_banco"] = info
  save_config(config_data)
  await interaction.response.send_message(
      embed=emb_base(
          "PIX ATUALIZADO COM SUCESSO",
          formatar_pix_box(),
          cor=discord.Color.teal(),
      ),
      ephemeral=True,
  )


@bot.tree.command(
    name="set_tabela",
    description="Atualiza a tabela de valores de uma modalidade (1x1, 2x2, 3x3, 4x4)",
)
@app_commands.checks.has_permissions(administrator=True)
@app_commands.choices(
    modo=[
        app_commands.Choice(name="1x1", value="1x1"),
        app_commands.Choice(name="2x2", value="2x2"),
        app_commands.Choice(name="3x3", value="3x3"),
        app_commands.Choice(name="4x4", value="4x4"),
    ]
)
async def set_tabela(
    interaction: discord.Interaction,
    modo: app_commands.Choice[str],
    descricao_valor: str,
):
  config_data["tabela_valores"][modo.value] = descricao_valor
  save_config(config_data)
  await interaction.response.send_message(
      embed=emb_base(
          "TABELA ATUALIZADA",
          formatar_tabela_valores(),
          cor=discord.Color.gold(),
      ),
      ephemeral=True,
  )


@bot.tree.command(
    name="tabela_valores",
    description="Exibe a tabela completa de valores e o Pix atual",
)
async def tabela_valores(interaction: discord.Interaction):
  await interaction.response.send_message(
      embed=emb_base(
          "TABELA DE VALORES & PIX",
          f"{formatar_tabela_valores()}\n{formatar_pix_box()}",
          cor=discord.Color.gold(),
      )
  )


@bot.tree.command(
    name="mediador",
    description="Envia chamado oficial de mediacao com dados do Pix",
)
@app_commands.checks.has_permissions(manage_channels=True)
async def mediador_cmd(
    interaction: discord.Interaction,
    modalidade: str,
    observacao: str = "Aguardando confirmacao de todos os jogadores.",
):
  emb = emb_base(
      f"MEDIACAO INICIADA • {modalidade.upper()}",
      (
          f"**Mediador:** {interaction.user.mention}\n"
          f"**Status:** `{observacao}`\n\n"
          f"{formatar_pix_box()}"
      ),
      cor=discord.Color.green(),
      topo="FLACK MEDIACAO",
  )
  await interaction.channel.send(embed=emb)
  await interaction.response.send_message(
      "Chamado de mediacao enviado.", ephemeral=True
  )


@bot.tree.command(
    name="analise",
    description="Abre ficha de analise / SS com botoes de veredito",
)
@app_commands.checks.has_permissions(manage_messages=True)
async def analise_cmd(
    interaction: discord.Interaction,
    jogador: discord.Member,
    motivo: str,
):
  emb = emb_base(
      "FICHA DE ANALISE / SS",
      (
          f"**Jogador:** {jogador.mention} (`{jogador.id}`)\n"
          f"**Analista:** {interaction.user.mention}\n"
          f"**Motivo:** {motivo}"
      ),
      cor=discord.Color.orange(),
      topo="FLACK ANALISE",
  )
  await interaction.channel.send(embed=emb, view=AnaliseStatusView())
  await interaction.response.send_message(
      "Ficha de analise enviada.", ephemeral=True
  )


@bot.tree.command(
    name="ticket_painel", description="Envia o painel de tickets com botoes"
)
@app_commands.checks.has_permissions(administrator=True)
async def ticket_painel(interaction: discord.Interaction):
  await interaction.channel.send(
      embed=emb_base(
          "CENTRAL DE ATENDIMENTO",
          "Clique na opcao desejada para abrir seu atendimento privado.",
          cor=discord.Color.blurple(),
      ),
      view=PainelTicketView(),
  )
  await interaction.response.send_message("Painel enviado.", ephemeral=True)


@bot.tree.command(
    name="fila_painel", description="Cria um painel de fila interativo"
)
@app_commands.checks.has_permissions(manage_channels=True)
@app_commands.choices(
    modalidade=[
        app_commands.Choice(name="1x1", value="1x1"),
        app_commands.Choice(name="2x2", value="2x2"),
        app_commands.Choice(name="3x3", value="3x3"),
        app_commands.Choice(name="4x4", value="4x4"),
    ],
    plataforma=[
        app_commands.Choice(name="Mobile", value="mobile"),
        app_commands.Choice(name="Emulador", value="emu"),
        app_commands.Choice(name="Misto", value="misto"),
    ],
)
async def fila_painel(
    interaction: discord.Interaction,
    modalidade: app_commands.Choice[str],
    plataforma: app_commands.Choice[str],
):
  limites = {"1x1": 2, "2x2": 4, "3x3": 6, "4x4": 8}
  chave = f"{modalidade.value}-{plataforma.value}"
  fv = FilaView(chave=chave, limite=limites[modalidade.value])
  await interaction.channel.send(embed=fv.embed_fila(), view=fv)
  await interaction.response.send_message(
      f"Fila `{chave}` criada.", ephemeral=True
  )


@bot.tree.command(name="anuncio", description="Publica um anuncio formatado")
@app_commands.checks.has_permissions(manage_messages=True)
async def anuncio_cmd(
    interaction: discord.Interaction, titulo: str, mensagem: str
):
  await interaction.channel.send(
      embed=emb_base(
          titulo.upper(),
          mensagem.replace("\\n", "\n"),
          cor=discord.Color.from_rgb(120, 40, 220),
          topo=f"AVISO • {interaction.user.display_name.upper()}",
      )
  )
  await interaction.response.send_message("Anuncio enviado.", ephemeral=True)


@bot.tree.command(name="clear", description="Apaga mensagens do canal")
@app_commands.checks.has_permissions(manage_messages=True)
async def clear_cmd(interaction: discord.Interaction, quantidade: int):
  if quantidade < 1 or quantidade > 100:
    await interaction.response.send_message(
        "Informe um valor entre 1 e 100.", ephemeral=True
    )
    return
  await interaction.response.defer(ephemeral=True)
  apagadas = await interaction.channel.purge(limit=quantidade)
  await interaction.followup.send(
      f"{len(apagadas)} mensagem(ns) removida(s).", ephemeral=True
  )


@bot.tree.command(name="lock", description="Tranca o canal atual")
@app_commands.checks.has_permissions(manage_channels=True)
async def lock_cmd(interaction: discord.Interaction):
  await interaction.channel.set_permissions(
      interaction.guild.default_role, send_messages=False
  )
  await interaction.response.send_message("Canal trancado.")


@bot.tree.command(name="unlock", description="Destranca o canal atual")
@app_commands.checks.has_permissions(manage_channels=True)
async def unlock_cmd(interaction: discord.Interaction):
  await interaction.channel.set_permissions(
      interaction.guild.default_role, send_messages=True
  )
  await interaction.response.send_message("Canal destrancado.")


@bot.tree.command(name="mute", description="Aplica castigo temporario")
@app_commands.checks.has_permissions(moderate_members=True)
async def mute_cmd(
    interaction: discord.Interaction,
    membro: discord.Member,
    minutos: int,
    motivo: str = "Sem motivo",
):
  await membro.timeout(
      datetime.timedelta(minutes=minutos), reason=motivo
  )
  await interaction.response.send_message(
      f"{membro.mention} mutado por `{minutos} min`. Motivo: {motivo}"
  )


@bot.tree.command(name="kick", description="Expulsa um membro")
@app_commands.checks.has_permissions(kick_members=True)
async def kick_cmd(
    interaction: discord.Interaction,
    membro: discord.Member,
    motivo: str = "Sem motivo",
):
  await membro.kick(reason=motivo)
  await interaction.response.send_message(
      f"{membro.mention} expulso. Motivo: {motivo}"
  )


@bot.tree.command(name="ban", description="Bane um membro")
@app_commands.checks.has_permissions(ban_members=True)
async def ban_cmd(
    interaction: discord.Interaction,
    membro: discord.Member,
    motivo: str = "Sem motivo",
):
  await membro.ban(reason=motivo)
  await interaction.response.send_message(
      f"{membro.mention} banido. Motivo: {motivo}"
  )


@bot.tree.error
async def on_app_command_error(
    interaction: discord.Interaction, error: app_commands.AppCommandError
):
  msg = (
      "Sem permissao para usar este comando."
      if isinstance(error, app_commands.MissingPermissions)
      else f"Erro: `{error}`"
  )
  if interaction.response.is_done():
    await interaction.followup.send(msg, ephemeral=True)
  else:
    await interaction.response.send_message(msg, ephemeral=True)


TOKEN = os.getenv("TOKEN_FLACK") or os.getenv("DISCORD_TOKEN")
if not TOKEN:
  raise RuntimeError(
      "Variavel TOKEN_FLACK (ou DISCORD_TOKEN) nao encontrada no ambiente."
  )

bot.run(TOKEN)
