// Test the dashboard logic with a minimal DOM and the HTTP API on a local fixture.
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import assert from 'node:assert/strict';
const url='http://127.0.0.1:18483';
const html=readFileSync('app/templates/r6c.html','utf8');
class Element {
  children=[];
  append(e){this.children.push(e)}
  replaceChildren(...items){this.children=items}
  showModal(){this.open=true}
  close(){this.open=false;this.onclose()}
}
const elements=Object.fromEntries([...html.matchAll(/ id="(\w+)"/g)].map(m=>[m[1],new Element()]));
const scope={
  document:{getElementById:id=>elements[id],createElement:()=>new Element()},
  fetch:(p,o)=>fetch(url+p,o),AbortSignal, Option:Element, setTimeout:()=>0,clearTimeout:()=>{}
};
const script=html.split('<script>')[1].split('</script>')[0];
await runInNewContext(script,scope);
assert.equal(elements.cards.children.length,4);
const submit=()=>elements.form.onsubmit({preventDefault(){}});
scope.openEditor(1);
elements.codec.value='h265';
elements.kbps.value='1350';
elements.secret.value='bad';
await submit();
assert.match(elements.error.textContent,/Ongeldige/);
elements.secret.value='a'.repeat(40);
await submit();
assert.equal(elements.secret.value,'');
assert.equal((await scope.request('settings')).profiles['1'].kbps,1350);
scope.openEditor(2);
elements.codec.value='mjpeg';
scope.rate();
assert.equal(elements.encode.disabled,true);
elements.cancel.onclick();
elements.scan.onclick();
elements.secret.value='a'.repeat(40);
await submit();
assert.match(elements.notice.textContent,/Scan aangevraagd/);
console.log('UI logic and HTTP fixture OK');
