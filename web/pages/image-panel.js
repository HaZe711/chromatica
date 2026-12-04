import {element, send} from '/static/core.js';
import {prepareImage, imageAPI} from '/static/image-tools.js';

export function imagePanel() {
  let state = {items:[], options:{}}, signature = '', busy = false;
  let writes = Promise.resolve();
  const status = element('p', {className:'hint', role:'status', 'aria-live':'polite'});
  const gallery = element('div', {className:'image-gallery'});
  const controls = [];
  const report = error => { status.textContent = error.message || String(error); };
  const update = data => {
    writes = writes.catch(() => {}).then(() => imageAPI('PATCH',data)).then(draw).catch(report);
    return writes;
  };
  function select(label, key, choices) {
    const input = element('select', {onchange:() => update({[key]:+input.value})},
      ...choices.map(([value,text]) => element('option',{value,textContent:text})));
    controls.push([input,key]);
    return element('label', {className:'image-control'}, element('span',{textContent:label}), input);
  }
  function range(label,key) {
    const input = element('input',{type:'range',min:0,max:1,step:0.01, 'aria-label':label,
      onchange:() => update({[key]:+input.value})});
    controls.push([input,key]);
    return element('label',{className:'image-control'},element('span',{textContent:label}),input);
  }
  async function upload(files) {
    if (busy) return;
    busy = true; picker.disabled = true;
    const errors = [];
    try {
      for (const [i,file] of [...files].entries()) {
        status.textContent = `Подготовка ${i+1} из ${files.length}: ${file.name}`;
        try { draw(await imageAPI('POST',await prepareImage(file))); }
        catch (error) { errors.push(`${file.name}: ${error.message}`); }
      }
      status.textContent = errors.length ? errors.join(' · ') : 'Готово. Выберите изображение и нажмите «Показать».';
    } finally { busy = false; picker.disabled = false; picker.value = ''; }
  }
  const picker = element('input',{type:'file',multiple:true,accept:'image/jpeg,image/png,image/webp',
    'aria-label':'Добавить изображения', onchange:() => upload(picker.files)});
  const panel = element('div',{className:'card image-panel'},
    element('h2',{textContent:'Изображения под музыку'}),
    element('p',{className:'hint',textContent:'Добавьте до 24 картинок или перетащите их сюда. JPEG, PNG, WebP. Изображения хранятся на этом компьютере и доступны всем экранам.'}),
    picker, status, gallery,
    element('div',{className:'image-controls'},
      select('Кадр','fit',[[0,'Заполнить экран'],[1,'Показать целиком']]),

      range('Фокус по горизонтали','focus_x'), range('Фокус по вертикали','focus_y'),
      select('Смена изображений','interval',[[0,'Не менять'],[10,'Каждые 10 с'],[15,'Каждые 15 с'],[30,'Каждые 30 с'],[60,'Каждую минуту'],[120,'Каждые 2 минуты']])) ,
    element('p',{className:'hint',textContent:'Шесть цветов картинки слушают каждый свою полосу спектра: тёмные — бас, светлые — верха; похожие на них места разгораются. Как подавать картинку — обесцвечивание, затемнение, сила акцента, засветка, волны — настраивается ползунками самой сцены на экране, там же есть режим «авто». Смена картинок идёт по порядку с плавным переходом, фокус работает в режиме заполнения. «Палитра» переносит цвета картинки в общую палитру — для лент и других сцен.'}));
  panel.addEventListener('dragover',e => { e.preventDefault(); panel.classList.add('dropping'); });
  panel.addEventListener('dragleave',() => panel.classList.remove('dropping'));
  panel.addEventListener('drop',e => { e.preventDefault(); panel.classList.remove('dropping'); upload(e.dataTransfer.files); });
  function draw(next) {
    state = next;
    for (const [input,key] of controls) if (document.activeElement !== input) input.value = state.options[key];
    const nextSignature = JSON.stringify([state.items,state.options.selected]);
    if (signature === nextSignature) return;
    signature = nextSignature;
    gallery.replaceChildren(...state.items.map(item => {
      const picture = element('button',{className:'image-pick',title:item.name,
        onclick:() => update({selected:item.id})}, element('img',{src:`/api/images/${item.id}.jpg`,alt:item.name,loading:'lazy'}));
      const palette = element('div',{className:'image-swatches'}, ...item.colors.map(c =>
        element('span',{style:{background:`rgb(${c.map(v => Math.round(v*255)).join(',')})`}})));
      return element('div',{className:`image-card${state.options.selected === item.id ? ' selected' : ''}`},picture,
        element('span',{className:'image-name',textContent:item.name,title:item.name}),palette,
        element('div',{className:'row'},
          element('button',{textContent:'Показать',onclick:async () => {
            try { draw(await imageAPI('PATCH',{selected:item.id})); send({type:'screen_scene',name:'image'}); }
            catch(error) { report(error); }
          }}),
          element('button',{textContent:'Палитра',title:'Применить эти цвета к общей палитре',onclick:() => {
            item.colors.forEach((color,index) => send({type:'palette_color',index,color}));
            status.textContent = 'Палитра применена. Её можно изменить и сохранить в блоке палитры.';
          }}),
          element('button',{textContent:'Удалить',onclick:async () => {
            try { draw(await imageAPI('DELETE',undefined,item.id)); } catch(error) { report(error); }
          }})));
    }));
    if (!state.items.length) gallery.append(element('p',{className:'hint',textContent:'Коллекция пока пуста. Начните с фотографии с отчётливыми контурами или цветного рисунка.'}));
  }
  async function poll() {
    try { if (!busy) draw(await imageAPI()); } catch(error) { report(error); }
    setTimeout(poll,3000);
  }
  poll();
  return panel;
}
