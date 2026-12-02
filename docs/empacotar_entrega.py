"""Monta cópias locais da entrega sem commit, push ou postagem externa."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'output'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    names = subprocess.check_output(
        ['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=ROOT
    ).decode('utf-8').split('\0')
    sources=sorted({p for p in names if p and p.split('/')[0] not in ('output','tmp','.git','.tools')
                    and not (ROOT/p).is_relative_to(OUT) and (ROOT/p).is_file()})
    # Preserve the checklist link in the copy of the repository, too.
    sources.append('output/CHECKLIST_AVA.md')
    for p in sources:
        target=OUT/'fontes'/p
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(ROOT/p,target)
    repo=OUT/'repositorio'
    repo.mkdir(exist_ok=True)
    with ZipFile(repo/'Repositorio_Grupo_1_atual.zip','w',ZIP_DEFLATED) as z:
        for p in sources:
            z.write(ROOT/p,p)
    bundle=repo/'Repositorio_Grupo_1_historico.bundle'
    if not bundle.exists():
        temp=repo/'historico_em_preparacao.bundle'
        subprocess.run(['git','bundle','create',str(temp),'--all'],cwd=ROOT,check=True)
        temp.replace(bundle)
    post_mortem=(ROOT/'POST_MORTEM.md').read_text(encoding='utf-8')
    post_mortem=re.sub(r'\]\(((?:docs|arvore_b|results|output)/)', r'](../fontes/\1', post_mortem)
    (repo/'POST_MORTEM.md').write_text(post_mortem,encoding='utf-8')
    artifacts=[
        'CHECKLIST_AVA.md','pdf/Relatorio_Tecnico_Grupo_1.pdf',
        'pdf/Relatorio_IA_Grupo_1.pdf','pdf/Folha_de_Rosto_Grupo_1.pdf',
        'slides/CBD_Avaliacao_2_Grupo_1.pptx','slides/CBD_Avaliacao_2_Grupo_1.pdf',
        'repositorio/Repositorio_Grupo_1_atual.zip',
        'repositorio/Repositorio_Grupo_1_historico.bundle','repositorio/POST_MORTEM.md',
    ]
    manifest={
        'base_git':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT).decode().strip(),
        'natureza':'copia de trabalho revisada; inclui alteracoes locais nao commitadas',
        'data_da_revisao':'2026-12-01',
        'historico_git':'bundle preservado como instantaneo historico; arquivos locais estao em fontes e no ZIP atual',
        'sha256_anexos':{p:sha(OUT/p) for p in artifacts},
        'sha256_fontes':{p:sha(ROOT/p) for p in sources},
    }
    (OUT/'MANIFESTO_ENTREGA.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    with ZipFile(OUT/'Pacote_Entrega_Grupo_1.zip','w',ZIP_DEFLATED) as z:
        for p in artifacts+['MANIFESTO_ENTREGA.json']:
            z.write(OUT/p,p)
        for p in sources:
            z.write(ROOT/p,'fontes/'+p)
    with ZipFile(OUT/'Pacote_Entrega_Grupo_1.zip') as z:
        assert z.testzip() is None
        for p,h in manifest['sha256_anexos'].items():
            assert hashlib.sha256(z.read(p)).hexdigest()==h,p
        for p,h in manifest['sha256_fontes'].items():
            assert hashlib.sha256(z.read('fontes/'+p)).hexdigest()==h,p
    print(f'Pacote conferido: {len(sources)} fontes e {len(artifacts)} anexos; sem envio externo.')


if __name__=='__main__':
    main()
