if(!Element.prototype.replaceChildren)Element.prototype.replaceChildren=function(...args){this.textContent='';this.append(...args)};
let visible=true,trial=null,expiry,deadline;
const defaults=()=>({interface:'eth0',profiles:DEFAULT_PROFILES,revision:0});
let sample=defaults(),stamp=new Date().toISOString();
sample.profiles[1].enabled=sample.profiles[2].enabled=true;
let addresses={eth0:{address:'192.168.2.150/24'},eth1:{}};
function fake(path,options){
 const data=options.body?JSON.parse(options.body):{};
 if(path==='settings')return sample;
 if(path.startsWith('settings?')){
  if(!['eth0','eth1'].includes(data.interface)||![1,2,3,4].every(n=>data.profiles?.[n]?.codec))throw Error('Ongeldige export');
  sample={...data,revision:sample.revision+1};
 }
 if(path==='update')throw Error('Installatie is uitgeschakeld in de demo.');
 if(path==='ports'){
  deadline=Date.now()+90000;const old=addresses;addresses=data;trial='demo';clearTimeout(expiry);
  expiry=setTimeout(()=>{addresses=old;trial=null;refresh()},90000);
 }
 if(path==='confirm'){clearTimeout(expiry);trial=null}
 if(path.startsWith('reset'))sample=defaults();
 if(path==='scan')stamp=new Date().toISOString();
 const slots=[1,2].map(n=>({slot:n,mac:'dc:36:43:c0:5f:'+(n===1?'14':'1f'),ip:'192.168.2.'+(89+n),destination:'239.255.255.255',udp_dport:50002+2*n,detected:true}));
 return {remaining:Math.max(0,Math.ceil((deadline-Date.now())/1000)),ports:addresses,trial,slots,interfaces:['eth0','eth1'],interface:sample.interface,scanned_at:stamp,overflow:[],fresh:true,
 workers:Object.fromEntries([1,2,3,4].map(n=>[n,sample.profiles[n].enabled?(n<=2?'receiving':'waiting'):'disabled'])),
 system:{host:'spindle-emos-01',version:'1 · demo',ram:28,temperature:47,load:0.62,kernel:'Linux ARM64'}};
}
function example(el,i){
 const road='<path fill="#749469" d="M0 128h400v132H0z"/><path fill="#525f69" d="M182 129h37l181 114v17H0v-17z"/><path stroke="#f4f1d8" stroke-width="4" d="M183 131 15 260m202-129 168 129M160 260l13-40m11-31 6-16m4-11 3-9"/><path stroke="#394952" stroke-width="6" d="M0 185l159-51m241 51-159-51"/><path fill="#2c5258" d="M0 150V70l40 50 14-29 36 42 13-21 25 22zm400 0V60l-41 61-28-39-45 54z"/><rect x="216" y="146" width="57" height="51" fill="#222f3a" rx="4"/><rect x="213" y="120" width="63" height="65" fill="#e3e7e5"/><path stroke="#cf582d" stroke-width="9" d="M213 171h63"/><path stroke="#869aa3" d="M244 120v63"/>';
 let yard='<path fill="#647687" d="M0 145h400v115H0z"/><path stroke="#edb955" stroke-width="3" d="M10 260l165-112m200 112L235 148"/><path fill="none" stroke="#984a35" stroke-width="10" d="M60 167 91 45h175l31 122M25 67h340M98 45v114M252 45v114"/><path fill="none" stroke="#354753" stroke-width="2" d="M105 46 250 156M250 45 105 156M326 67v39m-47-39v39"/>';
 for(let n=0;n<9;n++)yard+='<g transform="translate('+[0,92,0,92,290,290,290,380,380][n]+' '+[171,171,126,126,193,148,103,193,148][n]+')"><rect width="89" height="43" fill="'+['#356283','#ba5837','#df923f','#0f706e'][n%4]+'"/><path stroke="#ffffff30" stroke-width="3" d="M7 3v37m10-37v37m10-37v37m10-37v37m10-37v37m10-37v37m10-37v37m10-37v37"/></g>';
 el.innerHTML='<svg viewBox="0 0 400 260" preserveAspectRatio="xMidYMid slice"><defs><linearGradient id="sky'+i+'" x2="0" y2="1"><stop stop-color="#75acca"/><stop offset="1" stop-color="#ecede1"/></linearGradient></defs><rect width="400" height="260" fill="url(#sky'+i+')"/><path fill="#a2b7ba" d="M0 150V98l47 16 70-18 76 34 56-23 45 8 106-26v61z"/>'+(i===1?yard:road)+'<rect y="227" width="400" height="33" fill="#112735" opacity=".85"/><text x="12" y="250" fill="white" font-size="17" font-family="monospace">DEMO   CAM 0'+i+'   '+new Date().toTimeString().slice(0,8)+'</text></svg>';
}
