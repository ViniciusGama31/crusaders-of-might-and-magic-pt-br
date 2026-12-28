"""Read back the translated files and compare them with the English input and UI compiler output."""
import argparse
import csv
import io
import json
import re
import zipfile
from pathlib import Path
from PIL import Image
from cmm import read_jsonl, validate, verify_build, outside_source
from cmm_fonts import Font
from cmm_formats import read_sound, sound_records, item_records
from cmm_textures import texture_replacements
from item_labels import protected

def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def emit(folder, name, header, values):
    with (folder/name).open("x", encoding="utf-8-sig", newline="") as stream:
        w = csv.writer(stream, delimiter=";")
        w.writerow(header.split())
        w.writerows(values)


def audit(root, catalog, stage, art, output):
    for folder in (root,stage,art):
        output = outside_source(folder,output)
    changes = validate(root,catalog)
    result = verify_build(stage)
    require(set(result["changed_ids"]) == {x["id"] for x in changes},"Catalog mismatch")
    index = read_jsonl(catalog)[1:]
    glyphs = set(Font.parse((stage/"Media/Fonts/smallfont.txt").read_bytes()).codes)
    actual = {x["key"]:x for x in sound_records(read_sound(stage))}
    captions = []
    for x in index:
        if x["kind"] != "sound":
            continue
        k = x["key"]
        y = actual[k]
        for field in ("audio","duration_raw","is_dialog","writable"):
            require(x[field]==y[field],(k,field))
        if not x["writable"]:
            require(x["source_en"]==y["source_en"],k)
            continue
        s = y["source_en"]
        require(s==x["target_ptbr"] and s.strip(),k)
        require(not set(s.encode("cp1252"))-glyphs,("glyph",k))
        duration = int(x["duration_raw"])
        captions.append([k,x["audio"],x["source_en"],s,len(s),duration,
                         (root/"Sound"/x["audio"]).is_file(),s==x["source_en"]])
    require(len(captions)==860 and len(actual)==1142,"Caption count")
    require(actual[1508]["source_en"]==actual[807]["source_en"]+" "+actual[808]["source_en"],"1508")
    require(actual[1509]["source_en"]==actual[808]["source_en"],"1509")
    before = (root/"script/items.ctx").read_bytes()
    after = (stage/"script/items.ctx").read_bytes()
    require(protected(before)==protected(after),"Modified item logic")
    rows = item_records(after)
    keys = [x["source_en"] for x in item_records(before) if x["kind"]=="item-key"]
    require(len(rows)==312 and len(keys)==len(result["item_labels"])==156,"Item count")
    inventory=[]
    for i,entry in enumerate(result["item_labels"]):
        key,label = rows[2*i:2*i+2]
        require(key["kind"]=="item-key" and key["source_en"]==entry["key"]==keys[i],i)
        require(label["kind"]=="item-name" and label["source_en"]==entry["display"],i)
        raw = entry["display"].encode("cp1252")
        require(len(raw)<=30 and not set(raw)-glyphs,entry["key"])
        inventory.append([entry["line"],entry["key"],entry["display"],len(raw),
                          "existente" if entry["existing"] else "adicionado"])
    expected = texture_replacements(root,art)
    require(len(expected)==35 and {"map1.tga","map1a.tga","map2.tga","map3.tga","map4.tga"}<=set(expected), "Incomplete graphics")
    texture_rows=[]
    with zipfile.ZipFile(root/"Textures/textures.zip") as old, zipfile.ZipFile(stage/"Textures/textures.zip") as out:
        require(old.namelist()==out.namelist() and out.testzip() is None,"ZIP layout")
        for name in old.namelist():
            previous = old.read(name)
            data = out.read(name)
            if name in ("smallfont.tga","largefont.tga"):
                continue
            require(data==expected.get(name,previous),name)
            if name not in expected:
                continue
            require(previous[:18]==data[:18],name)
            with Image.open(io.BytesIO(data)) as im,Image.open(io.BytesIO(previous)) as ref:
                if im.mode=="RGBA" and name!="questbook5.tga":
                    require(im.getchannel("A").tobytes()==ref.getchannel("A").tobytes(),name)
                if name=="questbook5.tga":
                    for j,(u,v) in enumerate(zip(im.getchannel("A").tobytes(),ref.getchannel("A").tobytes())):
                        require(u==v or (24<=j%im.width<118 and 119<=j//im.width<147),name)
                if re.match("ui-(cancel|delete|default)-",name):
                    for a,b in zip(im.get_flattened_data(),ref.get_flattened_data()):
                        require((a==(255,0,255))==(b==(255,0,255)),name)
                texture_rows.append([name,im.width,im.height,im.mode,"OK"])
        bg=Image.open(io.BytesIO(out.read("ui-bkg-main.tga")))
        for button,x,y in (("playgame",50,116),("options",421,116),("Quit",236,304)):
            image=Image.open(io.BytesIO(out.read(f"ui-{button}-n.tga")))
            require(bg.crop((x,y,x+168,y+120)).tobytes()==image.convert("RGB").tobytes(),button)
    output.mkdir()
    emit(output,"legendas.csv","id áudio inglês português bytes duração_bruta áudio_homônimo igual_ao_inglês",captions)
    emit(output,"itens.csv","linha_inglesa chave nome_exibido bytes campo_Name",inventory)
    emit(output,"graficos.csv","textura largura altura canais verificação",texture_rows)
    stats={"legendas":len(captions),"legendas_novas":sum(961<=x[0]<1480 or 1495<=x[0]<=1554 for x in captions),
           "sem_audio_homonimo":sum(not x[6] for x in captions),"max_bytes":max(x[4] for x in captions),
           "nomes":len(inventory),"adicionados":sum(not x["existing"] for x in result["item_labels"]),
           "graficos":len(texture_rows),"controle_visual_em_jogo":"pendente"}
    (output/"resumo.json").write_text(json.dumps(stats,indent=2),encoding="utf8")
    print(stats)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    for arg in ("root","catalog","stage","art","output"):
        p.add_argument(arg,type=Path)
    audit(**vars(p.parse_args()))
