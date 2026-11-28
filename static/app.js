'use strict';
const $=s=>document.querySelector(s), q=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let me=null, companies=[], current='dashboard', docsOffset=0, docsFilter='';
const titles={dashboard:['Resumen general','Un panorama de tus empresas y documentos recibidos.'],companies:['Empresas','Configuración de emisores y credenciales.'],documents:['Documentos','Documentos recibidos desde el ERP. Sin emisión fiscal.'],keys:['Integración ERP','Conexiones, empresas vinculadas y claves de envío.'],users:['Usuarios','Controlá quién accede y a qué empresas.'],audit:['Actividad','Registro de accesos y cambios administrativos.']};
function notify(message){$('#toast').textContent=message;$('#toast').hidden=false;clearTimeout(notify.timer);notify.timer=setTimeout(()=>$('#toast').hidden=true,5500)}
function showLogin(){me=null;$('#workspace').hidden=true;$('#login-view').hidden=false;$('#modal').close()}
async function api(path, options={}){
  const headers={...(options.headers||{})};
  if(options.body && !(options.body instanceof FormData)){headers['Content-Type']='application/json';options.body=JSON.stringify(options.body)}
  if(me && options.method && options.method!=='GET')headers['X-CSRF-Token']=me.csrf;
  const response=await fetch(path,{...options,headers});
  const data=await response.json().catch(()=>({detail:'Respuesta inesperada del servidor.'}));
  if(!response.ok){if(response.status===401)showLogin();throw new Error(typeof data.detail==='string'?data.detail:JSON.stringify(data.detail||data))}
  return data;
}
function table(headers,rows,empty='Todavía no hay registros.'){return `<div class="table-wrap"><table><thead><tr>${headers.map(h=>`<th>${q(h)}</th>`).join('')}</tr></thead><tbody>${rows.length?rows.join(''):`<tr><td colspan="${headers.length}" class="empty"><strong>${q(empty)}</strong>Los datos aparecerán aquí cuando se registren.</td></tr>`}</tbody></table></div>`}
function money(v){return Number(v).toLocaleString('es-PY',{maximumFractionDigits:2})}
function when(t){return new Date(t*1000).toLocaleString('es-PY')}
function companyName(id){return companies.find(c=>c.id===id)?.name||id}
function pill(active){return `<span class="pill ${active?'green':'gray'}">${active?'Activa':'Inactiva'}</span>`}
const isAdmin=()=>me?.role==='admin';
function docRows(rows){return rows.map(d=>`<tr><td><strong>${q(String(d.number).padStart(7,'0'))}</strong></td><td>${q(companyName(d.company_id))}</td><td>${q(d.client_name)}</td><td>${q(d.issue_date)}</td><td>₲ ${money(d.amount)}</td><td><span class="pill">Pendiente de validación</span></td><td><button class="quiet" data-document="${q(d.id)}">Ver detalle →</button></td></tr>`)}
function chart(series){if(!series.length)return '<div class="empty"><strong>Tu actividad empezará aquí</strong>Recibí el primer documento desde Arandu para ver la evolución.</div>';
 const max=Math.max(...series.map(s=>s.count),1),w=580,h=185,step=540/series.length;
 return `<svg class="chart" viewBox="0 0 ${w} ${h}" role="img" aria-label="Documentos recibidos por fecha de emisión"><line x1="20" y1="150" x2="570" y2="150"/>${series.map((s,i)=>{const height=s.count/max*110,x=25+i*step;return `<rect x="${x}" y="${150-height}" width="${Math.min(32,step-8)}" height="${height}" rx="4"/><text x="${x}" y="${140-height}">${s.count}</text><text x="${x}" y="175">${q(s.date.slice(5))}</text>`}).join('')}</svg>`}
async function load(page=current){
 current=page;$('#page-title').textContent=titles[page][0];$('#page-subtitle').textContent=titles[page][1];$('#breadcrumb').textContent=titles[page][0];
 document.querySelectorAll('[data-page]').forEach(b=>b.classList.toggle('selected',b.dataset.page===page));
 $('#content').innerHTML='<div class="card empty">Cargando…</div>';
 try{
 companies=await api('/api/companies');
 if(page==='dashboard'){
 const [stats,docs]=await Promise.all([api('/api/dashboard'),api('/api/documents?limit=5')]);
 $('#content').innerHTML=`<div class="stats">${[['▦','Empresas',stats.companies,'Registradas en tu espacio'],['▤','Documentos recibidos',stats.documents,'Guardados de forma persistente'],['◷','Pendientes',stats.pending,'Aún sin validación SIFEN'],['✓','Aprobados por DNIT',stats.approved,'Emisión no habilitada']].map(([icon,label,num,desc])=>`<div class="stat"><span class="stat-icon">${icon}</span><label>${label}</label><strong>${num}</strong><small>${desc}</small></div>`).join('')}</div><div class="grid2"><section class="card"><h3>Actividad de documentos</h3><p class="description">Cantidad recibida por fecha de emisión · últimos 14 días con actividad</p>${chart(stats.series)}</section><section class="card"><h3>Prepará tu operación</h3><p class="description">Los próximos pasos para conectar tu empresa.</p><ol class="steps"><li>Registrá tu empresa y sus datos</li><li>Asigná accesos a tu equipo</li><li>Creá una clave para Arandu</li><li>Completá la homologación SIFEN</li></ol></section></div><section class="card"><div class="section-head"><h3>Últimos documentos</h3><button class="quiet" data-page="documents">Ver todos →</button></div>${table(['Documento','Empresa','Cliente','Fecha','Importe','Estado',''],docRows(docs),'Sin documentos recibidos')}</section>`;
 }else if(page==='companies'){
 $('#content').innerHTML=`<div class="toolbar"><span class="muted">${companies.length} empresas registradas</span>${isAdmin()?'<button class="secondary" data-page="keys">Ir a Integración ERP</button>':''}</div><section class="card">${table(['Empresa','RUC','Estado','Certificado','Configuración'],companies.map(c=>`<tr><td><strong>${q(c.name)}</strong></td><td>${q(c.ruc)}-${q(c.dv)}</td><td>${pill(c.active)}</td><td>${c.has_certificate?`Vence ${q(c.cert_expires?.slice(0,10))}`:'Sin cargar'}</td><td>${isAdmin()?`<div class="inline-actions"><button class="secondary" data-company="${c.id}">Editar</button><button class="quiet" data-cert="${c.id}">PFX</button><button class="quiet" data-smtp="${c.id}">Correo</button><button class="quiet" data-csc="${c.id}">CSC</button></div>`:'Solo lectura'}</td></tr>`),'Vinculá una empresa desde Integración ERP')}</section>`;
 }else if(page==='documents'){
 const docs=await api(`/api/documents?limit=50&offset=${docsOffset}${docsFilter?'&company_id='+encodeURIComponent(docsFilter):''}`);
 $('#content').innerHTML=`<div class="toolbar"><select id="document-filter" aria-label="Filtrar empresa"><option value="">Todas mis empresas</option>${companies.map(c=>`<option value="${c.id}" ${c.id===docsFilter?'selected':''}>${q(c.name)}</option>`).join('')}</select><span class="muted">Hasta 50 documentos por página</span></div><section class="card">${docs.length ? table(['Documento','Empresa','Cliente','Fecha','Importe','Estado',''],docRows(docs)) : `<div class="empty"><strong>${docsFilter ? 'Esta empresa aún no tiene documentos recibidos.' : 'Todavía no llegaron documentos del ERP.'}</strong><p>Los comprobantes aparecen cuando el ERP los envía a SFe-Flow. Vincular una empresa habilita su configuración de envío.</p></div>`}<div class="form-actions"><button class="secondary" data-prev ${docsOffset===0?'disabled':''}>← Anterior</button><button class="secondary" data-next ${docs.length<50?'disabled':''}>Siguiente →</button></div></section>`;
 }else if(page==='keys'){
 const keys=await api('/api/keys');
 const erpPanel=await renderERPConnections();
 const keyTable=items=>table(['Nombre','Empresa','Conexión','Identificador','Estado',''],items.map(k=>`<tr><td>${q(k.name)}</td><td>${q(companyName(k.company_id))}</td><td>${q(k.connection_name||'Manual')}</td><td>${q(k.prefix)}…</td><td>${k.connection_paused&&k.active?'<span class="pill gray">En pausa</span>':pill(k.active)}</td><td>${k.active?`<button class="danger" data-revoke="${q(k.id)}">Revocar</button>`:''}</td></tr>`),'Sin claves de envío activas');
 const inactive=keys.filter(key=>!key.active);
 $('#content').innerHTML=`${erpPanel}<section class="card"><h3>Claves de envío</h3><p class="description">SFe-Flow genera la clave desde la empresa vinculada. El ERP la usa para enviar comprobantes de esa empresa.</p>${keyTable(keys.filter(key=>key.active))}${inactive.length?`<details><summary>Ver claves revocadas (${inactive.length})</summary>${keyTable(inactive)}</details>`:''}</section>`;
 }else if(page==='users'){
 const users=await api('/api/users');window._users=users;
 $('#content').innerHTML=`<div class="toolbar"><span class="muted">Administradores y usuarios asignados por empresa</span><button class="primary" data-new-user>＋ Nuevo usuario</button></div><section class="card">${table(['Nombre','Correo','Rol','Estado',''],users.map(u=>`<tr><td>${q(u.name)}</td><td>${q(u.email)}</td><td>${q(u.role)}</td><td>${pill(u.active)}</td><td><button class="secondary" data-user="${u.id}">Editar</button></td></tr>`))}</section><p class="tip">Administradores: gestión completa. Operadores y lectores: consulta de las empresas asignadas. La recepción desde el ERP utiliza una clave independiente.</p>`;
 }else if(page==='audit'){
 const rows=await api('/api/audit');
 $('#content').innerHTML=`<section class="card"><h3>Últimas 100 acciones</h3>${table(['Fecha y hora','Operador','Acción','Referencia'],rows.map(a=>`<tr><td>${q(when(a.created_at))}</td><td>${q(a.actor)}</td><td>${q(a.action)}</td><td>${q(a.target)}</td></tr>`))}</section>`;
 }
 }catch(e){$('#content').innerHTML=`<div class="card error">${q(e.message)}</div>`}
}
function openModal(title,html){$('#modal-title').textContent=title;$('#modal-body').innerHTML=html;if(!$('#modal').open)$('#modal').showModal()}
function field(label,name,value='',type='text',required=false){return `<label>${q(label)}<input name="${q(name)}" type="${type}" value="${q(value)}" ${required?'required':''}></label>`}
function bindForm(handler){const form=$('#modal form');form.addEventListener('submit',async event=>{event.preventDefault();const button=form.querySelector('[type=submit]');button.disabled=true;form.querySelector('.error').textContent='';try{await handler(new FormData(form));}catch(e){form.querySelector('.error').textContent=e.message}finally{button.disabled=false}})}
function actions(text='Guardar'){return `<p class="error" role="alert"></p><div class="form-actions"><button class="primary" type="submit">${text}</button></div>`}
function companyForm(id){const c=companies.find(c=>c.id===id);if(!c)return;
 openModal('Editar empresa',`<form><div class="form-grid">${field('Razón social','name',c.name,'text',true)}${field('RUC sin DV','ruc',c.ruc,'text',true)}${field('Dígito verificador','dv',c.dv,'text',true)}${field('Correo','email',c.email,'email')}${field('Dirección','address',c.address)}${field('Teléfono','phone',c.phone)}${field('Timbrado (8 dígitos)','timbrado',c.timbrado)}${field('Inicio de vigencia del timbrado','fecha_inicio_timbrado',c.fecha_inicio_timbrado,'date')}${field('Establecimiento','establecimiento',c.establecimiento||'001')}${field('Punto de expedición','punto_expedicion',c.punto_expedicion||'001')}</div><label><input name="active" type="checkbox" ${c.active!==false?'checked':''}> Empresa activa</label>${actions()}</form>`);
 $('#modal input[name=ruc]').readOnly=true;
 bindForm(async fd=>{const data=Object.fromEntries(fd);data.active=fd.has('active');data.fecha_inicio_timbrado=data.fecha_inicio_timbrado||null;await api('/api/companies/'+id,{method:'PUT',body:data});$('#modal').close();notify('Empresa guardada.');await load()});
}
function userForm(id){const u=(window._users||[]).find(u=>u.id===id)||{};
 openModal(id?'Editar usuario':'Nuevo usuario',`<form><div class="form-grid">${field('Nombre','name',u.name,'text',true)}${field('Correo','email',u.email,'email',true)}${field(id?'Nueva contraseña (vacía: conservar)':'Contraseña (mínimo 12 caracteres)','password','','password',!id)}<label>Rol<select name="role">${['admin','operator','viewer'].map(r=>`<option ${u.role===r?'selected':''}>${r}</option>`).join('')}</select></label></div><label><input name="active" type="checkbox" ${u.active!==false?'checked':''}> Usuario activo</label><p class="tip" data-admin-scope>El administrador tiene acceso a todas las empresas, incluidas las que se vinculen después.</p><div data-company-scope><label>Empresas asignadas</label><div class="checks">${companies.map(c=>`<label><input type="checkbox" name="company_ids" value="${c.id}" ${(u.company_ids||[]).includes(c.id)?'checked':''}>${q(c.name)}</label>`).join('')||'Vinculá una empresa primero.'}</div></div>${actions()}</form>`);
 const role=$('#modal select[name=role]');
 if(!id)role.value='viewer';
 const syncScope=()=>{
  const all=role.value==='admin';
  const scope=$('#modal [data-company-scope]');
  scope.hidden=all;
  $('#modal [data-admin-scope]').hidden=!all;
  scope.querySelectorAll('input').forEach(input=>input.disabled=all);
 };
 role.addEventListener('change',syncScope);
 syncScope();
 bindForm(async fd=>{const data={name:fd.get('name'),email:fd.get('email'),password:fd.get('password')||null,role:fd.get('role'),active:fd.has('active'),company_ids:fd.get('role')==='admin'?[]:fd.getAll('company_ids')};await api('/api/users'+(id?'/'+id:''),{method:id?'PUT':'POST',body:data});$('#modal').close();if(id===me.id){showLogin();notify('Usuario guardado. Iniciá sesión nuevamente.')}else{notify('Usuario guardado.');await load()}});
}
const erpBase = '/api/erp-connections';

async function renderERPConnections() {
  const [connections, targets] = await Promise.all([api(erpBase), api(erpBase + '/targets')]);
  const labels = new Map(targets.map(target => [target.id, target.label]));
  const rows = items => items.map(item => `<tr><td><strong>${q(item.name)}</strong></td><td>${q(labels.get(item.target) || item.target)}</td><td>${item.active ? pill(true) : '<span class="pill gray">En pausa</span>'}</td><td><div class="inline-actions"><button type="button" class="secondary" data-erp-manage="${q(item.id)}">Ver empresas</button><button type="button" class="quiet" data-erp-test="${q(item.id)}">Probar</button><button type="button" class="quiet" data-erp-edit="${q(item.id)}">Editar</button>${item.active ? `<button type="button" class="secondary" data-erp-disable="${q(item.id)}">Pausar</button>` : `<button type="button" class="primary" data-erp-enable="${q(item.id)}">Reactivar</button>`}</div></td></tr>`);
  window.sfeERPConnections = {connections, targets};
  const columns=['Conexión','Servidor','Estado','Acciones'];
  const paused=connections.filter(item=>!item.active);
  return `<section class="card"><div class="section-head"><h3>Conexiones ERP</h3><button class="primary" data-erp-new>Agregar conexión</button></div><p class="description">Cada conexión usa una clave técnica para consultar el catálogo del ERP. Se guarda una sola vez.</p>${table(columns, rows(connections.filter(item=>item.active)), 'Todavía no hay conexiones activas')}${paused.length?`<details><summary>Ver conexiones en pausa (${paused.length})</summary>${table(columns,rows(paused))}</details>`:''}</section>`;
}

function connectionERPForm(id) {
  const {connections, targets} = window.sfeERPConnections;
  const current = connections.find(connection => connection.id === id);
  const available = current ? targets.filter(target => target.id === current.target) : targets;
  openModal(current ? 'Editar conexión ERP' : 'Agregar conexión ERP', `<form>${field('Nombre de la conexión','name',current?.name || '','text',true)}<label>Servidor ERP<select name="target" required>${available.map(target => `<option value="${q(target.id)}">${q(target.label)}</option>`).join('')}</select></label><p class="tip">${current ? 'Podés cambiar el nombre. Dejá la clave vacía para conservar la que usa la conexión.' : 'Ingresá la clave de lectura configurada en el servidor ERP. Para AranduJAR, es la clave que configuraron en el .11.'}</p>${field(current ? 'Cambiar clave de lectura (opcional)' : 'Clave de lectura del ERP','token','','password',!current)}${actions(current ? 'Guardar cambios' : 'Probar y guardar')}</form>`);
  bindForm(async fd => {
    const data=Object.fromEntries(fd);
    if (current && !data.token.trim()) delete data.token;
    await api(erpBase + (current ? '/' + current.id : ''), {method: current ? 'PUT' : 'POST', body:data});
    $('#modal').close();
    notify(current ? 'Conexión actualizada.' : 'Conexión comprobada y guardada.');
    await load('keys');
  });
}

async function manageERPCompanies(id) {
  const current = window.sfeERPConnections.connections.find(connection => connection.id === id);
  const companies = await api(erpBase + '/' + id + '/companies');
  const rows = companies.map(company => `<tr><td>${q(company.name)}</td><td>${q(company.ruc)}-${q(company.dv)}</td><td>${company.has_key ? 'Tiene clave de envío' : current.active && company.active ? `<button class="secondary" data-erp-key="${q(company.id)}" data-erp-connection="${q(id)}">Generar clave de envío</button>` : '—'}</td></tr>`);
  openModal('Empresas · ' + current.name, `<div class="form-actions">${current.active ? `<button class="secondary" data-erp-catalog="${q(id)}">Consultar y vincular empresas</button>` : ''}</div>${table(['Empresa','RUC','Acciones'], rows, 'Todavía no hay empresas vinculadas')}`);
}

async function chooseERPCompanies(id) {
  const data = await api(erpBase + '/' + id + '/catalog');
  const options = data.companies.filter(company => !company.linked);
  if (!options.length) {
    notify('No hay empresas pendientes con razón social y RUC completo.');
    return;
  }
  const rows = options.map(company => `<label><input type="checkbox" name="company_ids" value="${q(company.external_id)}"> ${q(company.name)} · ${q(company.ruc)}-${q(company.dv)}</label>`);
  openModal('Vincular empresas del ERP', `<form>${rows.join('')}<p class="tip">Si el RUC ya está en SFe-Flow, se usa esa ficha. Configurá el timbrado en Empresas antes de preparar comprobantes.</p>${actions('Vincular seleccionadas')}</form>`);
  bindForm(async fd => {
    const company_ids = fd.getAll('company_ids');
    if (!company_ids.length) throw new Error('Seleccioná al menos una empresa.');
    await api(erpBase + '/' + id + '/companies', {method:'POST', body:{company_ids}});
    notify('Empresas vinculadas.');
    await manageERPCompanies(id);
  });
}

function createERPKey(connection, link) {
  openModal('Generar clave de envío', `<form><p>SFe-Flow genera una clave para esta empresa y conexión. Guardala en el backend del ERP cuando configures el envío de comprobantes.</p>${actions('Generar clave')}</form>`);
  bindForm(async () => {
    const result = await api(`${erpBase}/${connection}/companies/${link}/keys`, {method:'POST',body:{}});
    $('#modal-body').innerHTML = `<p>Copiá la clave de envío. Solo se muestra una vez.</p><pre>${q(result.token)}</pre>`;
    await load('keys');
  });
}

async function handleERPAction(data) {
  if ('erpNew' in data) connectionERPForm();
  if (data.erpEdit) connectionERPForm(data.erpEdit);
  if (data.erpManage) await manageERPCompanies(data.erpManage);
  if (data.erpCatalog) await chooseERPCompanies(data.erpCatalog);
  if (data.erpKey) createERPKey(data.erpConnection, data.erpKey);
  if (data.erpTest) {
    const result=await api(erpBase + '/' + data.erpTest + '/test', {method:'POST'});
    notify('Conexión correcta. Empresas disponibles en el ERP: ' + result.company_count + '.');
  }
  if (data.erpDisable && confirm('¿Pausar la conexión? Se guardarán las empresas y las claves para cuando la reactives.')) {
    await api(erpBase + '/' + data.erpDisable + '/disable', {method:'POST'});
    await load('keys');
  }
  if (data.erpEnable) {
    await api(erpBase + '/' + data.erpEnable + '/enable', {method:'POST'});
    notify('Conexión reactivada con la clave guardada.');
    await load('keys');
  }
}

function configForm(kind,id){const c=companies.find(c=>c.id===id);if(!c)return;
 if(kind==='cert'){openModal('Certificado digital · '+c.name,`<form><p class="tip">El archivo y su contraseña se guardan cifrados. La carga no habilita la emisión.</p><label>Certificado .pfx / .p12<input type="file" name="certificate" accept=".pfx,.p12" required></label>${field('Contraseña del certificado','password','','password')}${actions('Guardar certificado')}</form>`);bindForm(async fd=>{const data=await api(`/api/companies/${id}/certificate`,{method:'POST',body:fd});$('#modal').close();notify(data.detail);await load()})}
 if(kind==='smtp'){openModal('Configuración de correo · '+c.name,`<form><p class="tip">Se guarda para la siguiente etapa. Esta versión no envía correos ni simula una prueba de conexión.</p><div class="form-grid">${field('Servidor SMTP','host','','text',true)}<label>Puerto / cifrado<select name="port"><option value="587">587 · STARTTLS</option><option value="465">465 · TLS</option></select></label>${field('Usuario','username','','text',true)}${field('Contraseña (vacía: conservar)','password','','password')}${field('Correo remitente','sender','','email',true)}</div>${actions()}</form>`);bindForm(async fd=>{const data=Object.fromEntries(fd);data.port=Number(data.port);await api(`/api/companies/${id}/smtp`,{method:'PUT',body:data});$('#modal').close();notify('Configuración guardada; conexión SMTP aún no comprobada.');await load()})}
 if(kind==='csc'){openModal('CSC de homologación · '+c.name,`<form><p class="tip">Completá estos datos cuando cuentes con las credenciales de homologación. Se almacenan cifrados.</p>${field('Identificador CSC (4 dígitos)','id_csc','','text',true)}${field('Código de seguridad CSC','csc','','password',true)}${actions()}</form>`);bindForm(async fd=>{await api(`/api/companies/${id}/csc`,{method:'PUT',body:Object.fromEntries(fd)});$('#modal').close();notify('CSC guardado.');await load()})}
}
$('#login-form').addEventListener('submit',async event=>{event.preventDefault();const button=event.target.querySelector('button');button.disabled=true;$('#login-error').textContent='';try{await api('/api/v1/auth/login',{method:'POST',body:Object.fromEntries(new FormData(event.target))});event.target.reset();await start()}catch(e){$('#login-error').textContent=e.message}finally{button.disabled=false}});
$('#logout').onclick=async()=>{try{await api('/api/v1/auth/logout',{method:'POST'});showLogin()}catch(e){notify(e.message)}};
$('#refresh').onclick=()=>load();$('#modal-close').onclick=()=>$('#modal').close();
document.addEventListener('change',event=>{if(event.target.id==='document-filter'){docsFilter=event.target.value;docsOffset=0;load('documents')}});
document.addEventListener('click',async event=>{const b=event.target.closest('button');if(!b)return;const d=b.dataset;try{
 if(d.page){if(d.page==='documents')docsOffset=0;await load(d.page)}
 if(d.company)companyForm(d.company);
 if('newUser'in d)userForm();if(d.user)userForm(d.user);
 await handleERPAction(d);
 if(d.cert)configForm('cert',d.cert);if(d.smtp)configForm('smtp',d.smtp);if(d.csc)configForm('csc',d.csc);
 if(d.revoke&&confirm('¿Revocar esta clave? Arandu dejará de poder usarla.')){await api('/api/keys/'+d.revoke,{method:'DELETE'});await load()}
 if(d.document){const data=await api('/api/documents/'+d.document);openModal('Detalle del documento',`<p class="tip">Recepción local. Sin CDC ni aprobación fiscal.</p><pre>${q(JSON.stringify(data,null,2))}</pre>`)}
 if('prev'in d){docsOffset=Math.max(0,docsOffset-50);await load('documents')}if('next'in d){docsOffset+=50;await load('documents')}
 }catch(e){notify(e.message)}});
async function start(){try{me=await api('/api/me');$('#login-view').hidden=true;$('#workspace').hidden=false;$('#user-name').textContent=me.name;$('#avatar').textContent=me.name.slice(0,2).toUpperCase();document.querySelectorAll('[data-admin]').forEach(b=>b.hidden=!isAdmin());await load('dashboard')}catch(e){showLogin()}}
start();
