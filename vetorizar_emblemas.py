from pathlib import Path
import subprocess

pasta_origem = Path(r"c:\transfer\rpg_books\emblemas")
pasta_destino = pasta_origem / "svgs_brasil_em_chamas"
pasta_destino.mkdir(exist_ok=True)

vtracer_exe = pasta_origem / "vtracer.exe"

arquivos = [
    "frente-da-ordem-03.jpg",
    "a-torneira-01.jpg",
    "o-pulpito-01.jpg",
    "as-rotas-01.jpg",
    "o-cofre-01.jpg",
    "a-voz-01.jpg",
    "o medo-01.jpg",
    "a-bota-01.jpg",
    "igreja-da-verdade-03.jpg",
    "partido-da-liberdade-03.jpg",
]

for nome_arquivo in arquivos:
  entrada = pasta_origem / nome_arquivo
  if not entrada.exists():
    print(f"Arquivo não encontrado: {nome_arquivo}")
    continue

  saida = pasta_destino / f"{entrada.stem}.svg"

  comando = [
      str(vtracer_exe),
      "--input",
      str(entrada),
      "--output",
      str(saida),
      "--preset",
      "poster",
      "--mode",
      "polygon",  # Troque para "spline" se quiser curvas suaves nos arcos
      "--filter-speckle",
      "12",
      "--color-precision",
      "6",
      "--gradient-step",
      "32",
  ]

  subprocess.run(comando, check=True)
  print(f"Gerado: {saida}")