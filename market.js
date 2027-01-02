'use strict';

async function marketPage(id,params){
  const path='/api/market',page=$('market'),scopes=await api(path);
  if(id!==routeId)return;
  const heading=row(el('h2','Market','grow'));
  page.append(heading);
  if(!scopes.length){
    page.append(note('No market orders yet. A Host can allow CSV uploads in the society permission settings.'));
    return;
  }
  const scope=scopes.find(s=>s.entity===params.get('society'))||scopes[0],entity=scope.entity;
  const society=el('select');
  for(const s of scopes)option(society,s.entity,s.entity);
  society.value=entity;
  society.onchange=()=>location.hash='market?'+new URLSearchParams({society:society.value});
  heading.append(labeled('Society',society));
  const category=el('select'),area=el('select'),search=el('input');
  for(const v of ['','Local','Global'])option(area,v,v||'Both markets');
  search.type='search';search.placeholder='Find an item';
  const board=el('section',undefined,'panel civicPanel'),results=el('div');
  const detail=el('section',undefined,'panel civicPanel'),status=el('small');
  detail.hidden=true;status.role='status';
  if(scope.upload){
    const file=el('input'),upload=el('section',undefined,'panel civicPanel');
    file.type='file';file.accept='.csv,text/csv';
    const template='Category,Item,Market,Side,Price,Quantity,Society,CapturedAt\r\n';
    upload.append(row(labeled('Order CSV · up to 8 MiB',file),
      button('Download template',()=>saveFile(new Blob([template],{type:'text/csv'}),'market-orders.csv',1000)),
      button('Import CSV',async()=>{
        const source=file.files[0];
        if(!source||source.size>8*1024*1024)throw Error('Choose a CSV up to 8 MiB.');
        if(!confirm('Share the orders in '+source.name+' for '+entity+' with all signed-in members?'))return;
        status.textContent='Importing…';$('problem').textContent='';
        try{
          const response=await api(path+'?'+new URLSearchParams({entity}),{method:'POST',body:source});
          status.textContent=response.status;file.value='';await load();
        }catch(e){status.textContent='';throw e}
      },'primary')),note('One row per order. Use Category, Item, Market (Local or Global), Side (Buy or Sell) and Price. Quantity, Society and CapturedAt are optional.'),status);
    page.append(upload);
  }
  board.append(row(labeled('Market',area),labeled('Category',category),labeled('Search',search)),
    note('Highest buy and lowest sell per item. Each side uses its own most recent capture. Open Orders to compare with the previous capture.'),results);
  page.append(detail,board);
  let data=[],request=0;
  const when=s=>s?new Date(s).toLocaleString():'—';
  const price=n=>n==null?'—':String(n);
  async function showOrders(rowData){
    const turn=++request;
    const {category,item}=rowData;
    const orders=await api(path+'?'+new URLSearchParams({entity,category,item}));
    if(turn!==request||id!==routeId)return;
    detail.replaceChildren(row(withItemIcon(el('h3',category+' · '+item,'grow'),item),button('Close',()=>{detail.hidden=true})));
    for(const n of [1,2]){
      const entries=orders.filter(o=>o.sequence===n);
      if(!entries.length)continue;
      detail.append(el('h3',n===1?'Latest orders':'Previous orders'),table(entries.map(o=>({
        market:o.market,side:o.side,price:price(o.price),quantity:o.quantity,captured:when(o.captured)
      }))));
    }
    detail.hidden=false;detail.scrollIntoView({block:'start'});
  }
  function draw(offset=0){
    const query=search.value.trim().toLowerCase();
    const matches=data.filter(r=>(!area.value||area.value===r.market)&&(!category.value||category.value===r.category)
      &&r.item.toLowerCase().includes(query));
    const rows=matches.slice(offset,offset+100).map(r=>({
      category:r.category,item:r.item,market:r.market,best_buy:price(r.best_buy),best_sell:price(r.best_sell),
      orders:r.orders,buy_updated:when(r.buy_time),sell_updated:when(r.sell_time)
    }));
    const actions=row(el('strong',matches.length?((offset+1)+'–'+(offset+rows.length)+' of '+matches.length):'No matching orders','grow'));
    if(offset)actions.append(button('Previous',()=>draw(offset-100)));
    if(offset+100<matches.length)actions.append(button('Next',()=>draw(offset+100)));
    results.replaceChildren(actions);
    if(rows.length)results.append(table(rows,r=>button('Orders',()=>showOrders(r))));
  }
  async function load(){
    data=await api(path+'?'+new URLSearchParams({entity}));
    if(id!==routeId)return;
    ++request;detail.hidden=true;
    category.replaceChildren();option(category,'','All categories');
    for(const value of [...new Set(data.map(r=>r.category))].sort())option(category,value,value);
    draw();
  }
  area.onchange=category.onchange=search.oninput=()=>draw();
  await load();
}
