import asyncio
import json
import os
import re
import subprocess
import time
import urllib.request

import discord
from discord import app_commands
import requests
import yt_dlp

from modul.inti import TINGKAT_AUDIO, TINGKAT_VIDEO, bersihkan_error, tree


TIKWM_API = "https://www.tikwm.com/api/"
TIKWM_DASAR = "https://www.tikwm.com"
HEADER_UNDUH = {
    "User-Agent": (
        "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like"
        " Gecko) Chrome/131.0 Mobile Safari/537.36"
    )
}
MAKS_FOTO = 35


def format_durasi(detik):
  if not detik:
    return "tidak diketahui"
  jam, sisa = divmod(int(detik), 3600)
  menit, dtk = divmod(sisa, 60)
  if jam:
    return f"{jam}:{menit:02d}:{dtk:02d}"
  return f"{menit}:{dtk:02d}"


def link_threads(url):
  url_bawah = url.lower()
  return "threads.net" in url_bawah or "threads.com" in url_bawah


def link_tiktok(url):
  url_bawah = url.lower()
  return "tiktok.com" in url_bawah or "vxtiktok.com" in url_bawah


def link_foto_tiktok(url):
  return link_tiktok(url) and "/photo/" in url.lower()


def alamat_tikwm(link):
  if not link:
    return None
  if link.startswith("/"):
    return TIKWM_DASAR + link
  return link


def ambil_info_tikwm(url):
  terakhir = "tidak ada respons"
  for percobaan in range(3):
    try:
      res = requests.post(
          TIKWM_API,
          data={"url": url, "hd": 1},
          headers=HEADER_UNDUH,
          timeout=30,
      )
      hasil = res.json()
    except Exception as e:
      terakhir = bersihkan_error(e)
      time.sleep(1.5)
      continue
    if hasil.get("code") == 0 and hasil.get("data"):
      return hasil["data"]
    terakhir = str(hasil.get("msg") or "respons kosong")[:150]
    if "limit" in terakhir.lower():
      time.sleep(1.5 + percobaan)
      continue
    break
  raise Exception(
      f"tikwm gagal: {terakhir}. Kemungkinan postingan privat atau sudah"
      " dihapus."
  )


def simpan_dari_url(link, path):
  with requests.get(
      link, headers=HEADER_UNDUH, timeout=300, stream=True
  ) as res:
    res.raise_for_status()
    with open(path, "wb") as berkas:
      for potong in res.iter_content(64 * 1024):
        berkas.write(potong)
  if os.path.getsize(path) == 0:
    os.remove(path)
    raise Exception("File yang diterima kosong.")
  return path


def unduh_video_tikwm(info, batas, hd=True):
  kandidat = []
  if hd and info.get("hdplay"):
    kandidat.append(("HD", info["hdplay"]))
  if info.get("play"):
    kandidat.append(("SD", info["play"]))
  if not kandidat and info.get("wmplay"):
    kandidat.append(("SD", info["wmplay"]))
  if not kandidat:
    raise Exception("tikwm tidak memberi link video.")
  for label, link in kandidat:
    path = f"unduhan/tiktok_{int(time.time() * 1000)}.mp4"
    simpan_dari_url(alamat_tikwm(link), path)
    if os.path.getsize(path) <= batas:
      return path, label
    os.remove(path)
  raise Exception("Video TikTok melebihi batas upload server ini.")


def ekstrak_mp3(path_video, batas):
  for mutu in TINGKAT_AUDIO:
    keluar = f"{os.path.splitext(path_video)[0]}_{mutu}.mp3"
    proses = subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error", "-i", path_video,
            "-vn", "-c:a", "libmp3lame", "-b:a", f"{mutu}k", keluar,
        ],
        capture_output=True,
        timeout=300,
    )
    if proses.returncode != 0 or not os.path.exists(keluar):
      raise Exception(
          "ffmpeg gagal mengubah ke MP3: "
          + proses.stderr.decode("utf-8", "ignore")[-150:]
      )
    if os.path.getsize(keluar) <= batas:
      return keluar, mutu
    os.remove(keluar)
  raise Exception("MP3 tetap melebihi batas upload walau mutu sudah diturunkan.")


def unduh_tikwm(info, audio_saja, mutu, batas):
  if not audio_saja:
    return unduh_video_tikwm(info, batas, hd=mutu >= 720)
  path_video, _ = unduh_video_tikwm(info, 500 * 1024 * 1024, hd=False)
  try:
    return ekstrak_mp3(path_video, batas)
  finally:
    if os.path.exists(path_video):
      os.remove(path_video)


def unduh_foto_tikwm(info):
  daftar = []
  waktu = int(time.time() * 1000)
  for i, link in enumerate((info.get("images") or [])[:MAKS_FOTO], start=1):
    ekstensi = ".png" if ".png" in link.lower() else ".jpg"
    path = f"unduhan/foto_{waktu}_{i:02d}{ekstensi}"
    try:
      daftar.append(simpan_dari_url(alamat_tikwm(link), path))
    except Exception:
      continue
  musik = None
  info_musik = info.get("music_info") or {}
  link_musik = info_musik.get("play") or info.get("music")
  if link_musik:
    try:
      musik = simpan_dari_url(
          alamat_tikwm(link_musik), f"unduhan/lagu_{waktu}.mp3"
      )
    except Exception:
      musik = None
  if not daftar:
    raise Exception("Foto di postingan ini tidak bisa diunduh.")
  return daftar, musik


def opsi_dasar():
  opsi = {
      "outtmpl": "unduhan/%(title).60s.%(ext)s",
      "noplaylist": True,
      "restrictfilenames": True,
      "quiet": True,
      "js_runtimes": {"node": {}},
  }
  if os.path.exists("cookies.txt"):
    opsi["cookiefile"] = "cookies.txt"
  return opsi


def unduh_threads(url):
  header = {
      "User-Agent": (
          "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML,"
          " like Gecko) Chrome/126.0 Safari/537.36"
      ),
      "Accept": (
          "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
      ),
      "Accept-Language": "en-US,en;q=0.9",
      "Sec-Fetch-Dest": "document",
      "Sec-Fetch-Mode": "navigate",
      "Sec-Fetch-Site": "none",
      "Upgrade-Insecure-Requests": "1",
  }
  dasar = url.split("?")[0].rstrip("/")
  pola = [
      r'"video_versions"\s*:\s*\[\s*\{[^\]]*?"url"\s*:\s*"([^"]+)"',
      r'"playable_url(?:_quality_hd)?"\s*:\s*"([^"]+)"',
      r'property="og:video(?::secure_url)?"\s+content="([^"]+)"',
  ]
  for alamat in (url, dasar + "/embed/"):
    permintaan = urllib.request.Request(alamat, headers=header)
    try:
      with urllib.request.urlopen(permintaan, timeout=30) as respons:
        halaman = respons.read().decode("utf-8", "ignore")
    except Exception:
      continue
    for p in pola:
      hasil = re.search(p, halaman)
      if hasil:
        link = json.loads('"' + hasil.group(1) + '"').replace("&amp;", "&")
        path = f"unduhan/threads_{int(time.time())}.mp4"
        permintaan_video = urllib.request.Request(
            link, headers={"User-Agent": header["User-Agent"]}
        )
        with urllib.request.urlopen(
            permintaan_video, timeout=300
        ) as sumber, open(path, "wb") as berkas:
          berkas.write(sumber.read())
        return path
  raise Exception(
      "Video tidak ketemu di halaman Threads. Kemungkinan post privat atau"
      " bukan video."
  )


def ambil_info(target):
  if not target.startswith("http"):
    target = f"ytsearch1:{target}"
  with yt_dlp.YoutubeDL(opsi_dasar()) as ydl:
    info = ydl.extract_info(target, download=False)
  if "entries" in info:
    info = info["entries"][0]
  return info


def unduh(target, audio_saja, mutu):
  opsi = opsi_dasar()
  if audio_saja:
    opsi["format"] = "bestaudio/best"
    opsi["postprocessors"] = [{
        "key": "FFmpegExtractAudio",
        "preferredcodec": "mp3",
        "preferredquality": str(mutu),
    }]
  else:
    opsi["format"] = (
        f"bestvideo[height<={mutu}]+bestaudio/best[height<={mutu}]/best"
    )
    opsi["merge_output_format"] = "mp4"
  if not target.startswith("http"):
    target = f"ytsearch1:{target}"
  with yt_dlp.YoutubeDL(opsi) as ydl:
    info = ydl.extract_info(target, download=True)
    if "entries" in info:
      info = info["entries"][0]
    return info["requested_downloads"][0]["filepath"]


def unduh_bertahap(target, audio_saja, mutu_awal, batas):
  daftar = TINGKAT_AUDIO if audio_saja else TINGKAT_VIDEO
  for mutu in [m for m in daftar if m <= mutu_awal]:
    path = unduh(target, audio_saja, mutu)
    if os.path.getsize(path) <= batas:
      return path, mutu
    os.remove(path)
  raise Exception(
      "File tetap melebihi batas upload walau sudah diturunkan ke mutu paling"
      " rendah."
  )


def batas_upload(interaction):
  return (
      interaction.guild.filesize_limit if interaction.guild else 10 * 1024 * 1024
  )


def hapus_berkas(daftar):
  for path in daftar:
    if path and os.path.exists(path):
      try:
        os.remove(path)
      except OSError:
        pass


async def kirim_foto(interaction, foto, musik, judul):
  batas = batas_upload(interaction)
  kelompok = []
  sekarang = []
  ukuran = 0
  for path in foto:
    besar = os.path.getsize(path)
    if besar > batas:
      continue
    if sekarang and (len(sekarang) >= 10 or ukuran + besar > batas):
      kelompok.append(sekarang)
      sekarang, ukuran = [], 0
    sekarang.append(path)
    ukuran += besar
  if sekarang:
    kelompok.append(sekarang)
  if not kelompok:
    await interaction.followup.send(
        "Semua foto melebihi batas upload server ini.", ephemeral=True
    )
    return
  total = sum(len(k) for k in kelompok)
  for i, isi in enumerate(kelompok):
    teks = None
    if i == 0:
      teks = f"{judul[:150]}\n{total} foto dari TikTok."
    await interaction.followup.send(
        content=teks,
        files=[discord.File(p) for p in isi],
        ephemeral=True,
    )
  if musik and os.path.getsize(musik) <= batas:
    await interaction.followup.send(
        "Lagu latar postingan ini:",
        file=discord.File(musik),
        ephemeral=True,
    )


class PilihFormat(discord.ui.View):

  def __init__(self, target, pemilik, info_tikwm=None):
    super().__init__(timeout=300)
    self.target = target
    self.pemilik = pemilik
    self.info_tikwm = info_tikwm
    self.pesan = None

  async def interaction_check(self, interaction):
    if interaction.user.id != self.pemilik:
      await interaction.response.send_message(
          "Tombol ini bukan punyamu.", ephemeral=True
      )
      return False
    return True

  async def on_timeout(self):
    for anak in self.children:
      anak.disabled = True
    if self.pesan:
      try:
        await self.pesan.edit(view=self)
      except Exception:
        pass

  async def lewat_tikwm(self, audio_saja, mutu, batas):
    if self.info_tikwm is None:
      self.info_tikwm = await asyncio.to_thread(ambil_info_tikwm, self.target)
    return await asyncio.to_thread(
        unduh_tikwm, self.info_tikwm, audio_saja, mutu, batas
    )

  async def jalankan(self, interaction, audio_saja, mutu):
    for anak in self.children:
      anak.disabled = True
    await interaction.response.edit_message(
        content="Sedang diunduh, tunggu sebentar.", view=self
    )
    self.stop()
    batas = batas_upload(interaction)
    path = None
    hasil = None
    sumber = ""
    galat = []
    if self.info_tikwm is None:
      try:
        path, hasil = await asyncio.to_thread(
            unduh_bertahap, self.target, audio_saja, mutu, batas
        )
      except Exception as e:
        galat.append(f"yt-dlp: {bersihkan_error(e)}")
    if path is None and link_tiktok(self.target):
      try:
        path, hasil = await self.lewat_tikwm(audio_saja, mutu, batas)
        sumber = " lewat tikwm"
      except Exception as e:
        galat.append(bersihkan_error(e))
    if path is None:
      await interaction.followup.send(
          "Gagal download: " + "; ".join(galat)[:1800]
      )
      return
    if audio_saja:
      label = f"{hasil} kbps"
    elif isinstance(hasil, int):
      label = f"{hasil}p"
    else:
      label = str(hasil)
    try:
      await interaction.followup.send(
          f"Selesai ({label}{sumber}).", file=discord.File(path)
      )
    finally:
      hapus_berkas([path])

  @discord.ui.button(label="Video 720p", style=discord.ButtonStyle.primary)
  async def video_tinggi(
      self, interaction: discord.Interaction, tombol: discord.ui.Button
  ):
    await self.jalankan(interaction, False, 720)

  @discord.ui.button(label="Video 480p", style=discord.ButtonStyle.secondary)
  async def video_rendah(
      self, interaction: discord.Interaction, tombol: discord.ui.Button
  ):
    await self.jalankan(interaction, False, 480)

  @discord.ui.button(label="MP3", style=discord.ButtonStyle.success)
  async def audio(
      self, interaction: discord.Interaction, tombol: discord.ui.Button
  ):
    await self.jalankan(interaction, True, 192)


async def proses_foto_tiktok(interaction, info):
  foto, musik = [], None
  try:
    foto, musik = await asyncio.to_thread(unduh_foto_tikwm, info)
    await kirim_foto(interaction, foto, musik, info.get("title") or "Postingan")
  except Exception as e:
    await interaction.followup.send(
        f"Gagal mengunduh foto: {bersihkan_error(e)}", ephemeral=True
    )
  finally:
    hapus_berkas(foto + [musik])


@tree.command(name="download", description="Download video atau audio dari link/judul")
@app_commands.describe(target="Link video atau judul pencarian")
async def download(interaction: discord.Interaction, target: str):
  await interaction.response.defer(ephemeral=True)
  target = target.strip()
  info = None
  info_tikwm = None
  galat = []
  if not link_foto_tiktok(target):
    try:
      info = await asyncio.to_thread(ambil_info, target)
    except Exception as e:
      galat.append(f"yt-dlp: {bersihkan_error(e)}")
  if info is None and link_tiktok(target):
    try:
      info_tikwm = await asyncio.to_thread(ambil_info_tikwm, target)
    except Exception as e:
      galat.append(bersihkan_error(e))
  if info is None and info_tikwm is None:
    await interaction.followup.send(
        "Gagal mengambil info: " + "; ".join(galat)[:1800]
    )
    return
  if info_tikwm is not None and info_tikwm.get("images"):
    await proses_foto_tiktok(interaction, info_tikwm)
    return
  if info is not None:
    judul = info.get("title", "Media")
    durasi = info.get("duration", 0)
    thumb = info.get("thumbnail")
  else:
    judul = info_tikwm.get("title") or "Video TikTok"
    durasi = info_tikwm.get("duration", 0)
    thumb = alamat_tikwm(info_tikwm.get("cover") or info_tikwm.get("origin_cover"))
  deskripsi = f"**Judul:** {judul[:300]}\n**Durasi:** {format_durasi(durasi)}"
  if info is None:
    deskripsi += "\n**Sumber:** tikwm (TikTok menolak permintaan langsung)"
  embed = discord.Embed(
      title="Pilih Format Download",
      description=deskripsi,
      color=discord.Color.blurple(),
  )
  if thumb:
    embed.set_thumbnail(url=thumb)
  tampilan = PilihFormat(target, interaction.user.id, info_tikwm)
  pesan = await interaction.followup.send(embed=embed, view=tampilan, wait=True)
  tampilan.pesan = pesan
