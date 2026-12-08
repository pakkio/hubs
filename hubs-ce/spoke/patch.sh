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
# scheda Poly Pizza con ricerca dal vivo (la chiave resta nel servizio pizza.py).
# s.tags non va mai riassegnato: Spoke azzererebbe la scelta ripetendo la ricerca all'infinito.
must 'n\.registerSource\(new hm\(n\)\)'
must 'class hm extends Pa\{'
PIZZA=$(cat <<END
n.registerSource(function(s){s.searchDebounceTimeout=500;s.searchPlaceholder="Cerca su Poly Pizza (in inglese)...";s.tags=["Cibo","Oggetti sparsi","Armi","Trasporti","Arredi","Oggetti","Natura","Animali","Edifici","Persone","Scene","Altro"].map(function(l,i){return{label:l,value:String(i)}});s.searchLegalCopy="Search by Poly Pizza";s.search=async function(p){const c=p.tags?(p.tags.length?p.tags[0].value:""):"";const t=new Pa(this.editor,"Poly Pizza","https://$HOST/pizza/search.json?s="+encodeURIComponent((p.query?p.query:"")+","+c));await t.load();for(const a of t.assets){a.thumbnailUrl=a.id;a.initialProps.initialScale="fit"}return{results:t.assets,hasMore:!1}};return s}(new Pa(n,"Poly Pizza","https://$HOST/pizza/search.json"))),
END
)
sed -i "s|n\.registerSource(new hm(n))|${PIZZA}n.registerSource(new hm(n))|" "$F"
grep -qF '"Poly Pizza"' "$F"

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
