#!/bin/sh
# Modifica lo Spoke ufficiale: kit e suoni dal proprio server, nasconde le fonti che non funzionano.
set -eu
HOST="$1"
cd /www/spoke/assets/js
F=$(grep -lF 'Architecture Kit' project-page-*.js)
must() { grep -qE "$1" "$F" || { echo "non trovato: $1"; exit 1; }; }
for p in 'kits/architecture/ArchKit-' 'kits/rock/RocksKit' 'hubs-sound-pack/asset-manifest\.json' 'this\.name="Bing Images"' 'this\.name="Bing Videos"' 'this\.name="Tenor GIFs"'; do must "$p"; done
sed -i -E \
  -e "s#https://assets-prod\.reticulum\.io\.invalid/kits/architecture/ArchKit-[0-9a-f]+\.gltf#https://$HOST/kit/architettura.gltf#g" \
  -e "s#https://assets-prod\.reticulum\.io\.invalid/kits/rock/RocksKit[0-9a-z_-]+\.gltf#https://$HOST/kit/rocce.gltf#g" \
  -e "s#\"Hubs Sound Pack\",\"https://assets-prod\.reticulum\.io\.invalid/hubs-sound-pack/asset-manifest\.json\"#\"Suoni\",\"https://$HOST/kit/suoni/asset-manifest.json\"#g" \
  -e 's#this\.name="(Bing Images|Bing Videos|Tenor GIFs)"#this.name="\1",this.experimental=!0#g' \
  "$F"
# schede con ricerca dal vivo (Poly Pizza, Poly Haven, Wikimedia, Openverse, Pixabay, Freesound, GIPHY): i file e le chiavi
# passano dai servizi pizza.py e media.py. s.tags non va mai riassegnato: Spoke azzererebbe la scelta
# ripetendo la ricerca all'infinito.
must 'n\.registerSource\(new hm\(n\)\)'
must 'class hm extends Pa\{'
TABS=$(cat <<'END'
[["Poly Pizza","pizza",["Cibo","Oggetti sparsi","Armi","Trasporti","Arredi","Oggetti","Natura","Animali","Edifici","Persone","Scene","Altro"]],["Poly Haven","media/haven",["Arredi","Oggetti di scena","Natura","Decorazioni","Elettronica","Cibo","Industria","Veicoli"]],["Commons Immagini","media/commons-images",[]],["Commons Video","media/commons-video",[]],["Openverse","media/openverse",[]],["Pixabay Foto","media/pixabay-images",[]],["Pixabay Video","media/pixabay-video",[]],["Freesound","media/freesound",[]],["GIPHY","media/giphy",[]]].forEach(function(d){const base="https://$HOST/"+d[1]+"/search.json";const s=new Pa(n,d[0],base);s.searchDebounceTimeout=700;s.searchPlaceholder="Cerca su "+d[0]+" (meglio in inglese)...";s.searchLegalCopy=(d[0]==="GIPHY"?"Powered by ":"Search by ")+d[0];s.tags=d[2].map(function(l,i){return{label:l,value:String(i)}});s.search=async function(p){const c=p.tags?(p.tags.length?p.tags[0].value:""):"";const t=new Pa(this.editor,d[0],base+"?s="+encodeURIComponent((p.query?p.query:"")+","+c));await t.load();for(const a of t.assets){if(a.id.indexOf("/")>-1)a.thumbnailUrl=a.id;if(a.type==="Model")a.initialProps.initialScale="fit"}return{results:t.assets,hasMore:!1}};n.registerSource(s)}),
END
)
TABS=$(printf '%s' "$TABS" | sed "s/\$HOST/$HOST/g")
sed -i "s|n\.registerSource(new hm(n))|${TABS}n.registerSource(new hm(n))|" "$F"
grep -qF '"Pixabay Video"' "$F"

# nome nuovo, perche' i browser non riusino il file vecchio
OLD=${F#project-page-}; OLD=${OLD%.js}
NEW=$(sha256sum "$F" | cut -c1-20)
mv "$F" "project-page-$NEW.js"
grep -rlF "$OLD" /www/spoke | xargs sed -i "s/$OLD/$NEW/g"
# anche il file che lo richiama deve cambiare nome
E=$(ls entry-*.js | head -1)
EOLD=${E#entry-}; EOLD=${EOLD%.js}
ENEW=$(sha256sum "$E" | cut -c1-20)
mv "$E" "entry-$ENEW.js"
grep -rlF "$EOLD" /www/spoke | xargs sed -i "s/$EOLD/$ENEW/g"
grep -q "entry-$ENEW\.js" /www/spoke/pages/index.html
echo "ok: project-page-$NEW.js"
