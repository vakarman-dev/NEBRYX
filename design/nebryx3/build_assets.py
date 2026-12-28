from pathlib import Path
import json, subprocess, concurrent.futures, os
from PIL import Image, ImageDraw, ImageFont
from xml.sax.saxutils import escape
ROOT=Path(__file__).parent
P={
'dark':dict(bg='#151917',sidebar='#1B211D',surface='#242B26',raised='#2D3730',outline='#3D4940',text='#E8EFE8',muted='#A9B8AC',accent='#B2E0B8',onaccent='#183522',soft='#304B37',danger='#FFC0B4',warning='#F1D39B'),
'light':dict(bg='#F3F7F1',sidebar='#E6EFE5',surface='#FFFFFF',raised='#EEF4EC',outline='#CCD8CD',text='#233129',muted='#53665A',accent='#386B47',onaccent='#FFFFFF',soft='#CDE9CF',danger='#9C382B',warning='#805C16')}
(ROOT/'assets/theme-tokens.json').write_text(json.dumps({'colors':P,'radii':{'window':20,'card':18,'button':12,'chip':10},'spacing':[4,8,12,16,24,32],'font':'Noto Sans or system sans-serif','font_sizes':[12,14,16,20,28,36]},ensure_ascii=False,indent=2))
# Original geometrical stroke icons on 24×24 grid.
icons={
'overview':'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
'packages':'M3 7l9-4 9 4v10l-9 4-9-4z M3 7l9 4 9-4 M12 11v10 M7.5 5l9 4',
'updates':'M20 8a8 8 0 0 0-14-2L3 9 M3 3v6h6 M4 16a8 8 0 0 0 14 2l3-3 M21 21v-6h-6',
'drivers':'M5 5h14v14H5z M9 9h6v6H9z M8 2v3 M12 2v3 M16 2v3 M8 19v3 M12 19v3 M16 19v3 M2 8h3 M2 12h3 M2 16h3 M19 8h3 M19 12h3 M19 16h3',
'diagnostics':'M3 12h4l3-7 4 14 3-7h4 M4 4h16v16H4z',
'history':'M3 11a9 9 0 1 1 3 8 M3 5v6h6 M12 7v5l4 2',
'backup':'M3 8h18v13H3z M2 3h20v5H2z M9 12h6 M12 12v5 M9 15l3 3 3-3',
'settings':'M12 2l2 3 3-.1 2 3-.9 3 1 3-2 3-3-.1-2 3-2-3-3 .1-2-3 1-3-.9-3 2-3 3 .1z M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z',
'search':'M10 3a7 7 0 1 0 0 14 7 7 0 0 0 0-14z M15 15l6 6',
'install':'M12 3v12 M7 10l5 5 5-5 M4 17v4h16v-4',
'remove':'M4 6h16 M9 6V3h6v3 M6 6l1 15h10l1-15 M10 10v7 M14 10v7',
'check':'M4 12l5 5L20 6',
'alert':'M12 3L2 20h20z M12 9v5 M12 17h.1',
'error':'M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20z M8 8l8 8 M16 8l-8 8',
'terminal':'M3 4h18v16H3z M6 8l4 4-4 4 M13 16h5',
'network':'M2 9a16 16 0 0 1 20 0 M5 13a11 11 0 0 1 14 0 M8 17a6 6 0 0 1 8 0 M12 21h.1',
'storage':'M4 4h16v16H4z M4 14h16 M7 17h.1 M11 17h.1 M15 17h2',
'lock':'M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3 M12 14v3',
'chevron':'M9 5l7 7-7 7',
'info':'M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20z M12 11v6 M12 7h.1',
'close':'M6 6l12 12 M18 6L6 18',
'filter':'M3 4h18l-7 8v7l-4 2v-9z',
'clean':'M5 19l7-7 M12 12l5-8 4 4-8 5-5 8-5-5z',
'shield':'M12 2l8 3v7c0 5-8 10-8 10S4 17 4 12V5z M8 12l3 3 6-7',
'gpu':'M3 6h18v12H3z M7 18v3 M17 18v3 M9 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z M16 10h2 M16 14h2'}
for variant,p in P.items():
 for name,path in icons.items():
  f=ROOT/f'assets/icons/{variant}/{name}.svg'
  f.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 24 24"><path d="{path}" fill="none" stroke="{p["text"]}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>')
logo='<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512" viewBox="0 0 512 512"><rect x="22" y="22" width="468" height="468" rx="116" fill="#24332A"/><path d="M109 343V169l63-37 168 106V132l63 37v174l-63 37-168-106v106z" fill="#B2E0B8"/><path d="M109 343l63 37V274l-63 25zM340 238l63-25v-44l-63-37z" fill="#79B88B"/></svg>'
(ROOT/'assets/brand/nebryx.svg').write_text(logo)
env=dict(os.environ, XDG_CACHE_HOME='/tmp/nebryx3-cache', XDG_CONFIG_HOME='/tmp/nebryx3-config')
def render(f):
 target=f.with_suffix('.png')
 subprocess.run(['inkscape',str(f),'--export-filename='+str(target)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
paths=list((ROOT/'assets').rglob('*.svg'))
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex: list(ex.map(render,paths))
# Desktop UI design mockups. Text and controls drawn as vector-like shapes, using original icon assets.
regular='/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf'
bold='/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf'
def F(s,b=False):return ImageFont.truetype(bold if b else regular,s)
NAV=[('overview','Обзор'),('packages','Программы'),('updates','Обновления'),('drivers','Драйверы'),('diagnostics','Диагностика'),('history','История'),('backup','Восстановление'),('settings','Настройки')]
def mock(page,variant='dark'):
 p=P[variant]; img=Image.new('RGB',(1440,960),p['bg']); d=ImageDraw.Draw(img)
 def box(x,y,w,h,fill=None,r=16,outline=None):d.rounded_rectangle((x,y,x+w,y+h),radius=r,fill=fill or p['surface'],outline=outline,width=1)
 def txt(x,y,s,size=16,color=None,b=False):d.text((x,y),s,font=F(size,b),fill=color or p['text'])
 def icon(x,y,name,size=22): 
  a=Image.open(ROOT/f'assets/icons/{variant}/{name}.png').convert('RGBA').resize((size,size),Image.Resampling.LANCZOS);img.paste(a,(x,y),a)
 def button(x,y,w,s,primary=True):
  box(x,y,w,42,p['accent'] if primary else p['raised'],12)
  d.text((x+w/2,y+21),s,font=F(14,True),anchor='mm',fill=p['onaccent'] if primary else p['text'])
 def title(x,y,s,sub=None):
  txt(x,y,s,29,b=True)
  if sub:txt(x,y+47,sub,15,p['muted'])
 def card(x,y,w,h,label,value,detail,ic):
  box(x,y,w,h);box(x+18,y+18,42,42,p['soft'],12);icon(x+28,y+28,ic)
  txt(x+74,y+18,label,14,p['muted']);txt(x+74,y+40,value,23,b=True);txt(x+20,y+h-36,detail,13,p['muted'])
 def row(y,ic,name,detail,status=None,action=None):
  box(290,y,1118,72,p['surface'],12);box(306,y+14,44,44,p['raised'],10);icon(317,y+25,ic)
  txt(367,y+13,name,17,b=True);txt(367,y+40,detail,13,p['muted'])
  if status:txt(1000,y+25,status,13,p['muted'])
  if action:button(1248,y+15,145,action,False)
 def section(y,s):txt(290,y,s,19,b=True)
 # chrome
 d.rectangle((0,0,1440,54),fill=p['sidebar']);txt(24,16,'NEBRYX   /   UNIVERSAL',14,b=True);txt(1222,16,'3.0  •  Концепт',13,p['muted']);icon(1401,16,'close',18)
 d.rectangle((0,54,258,960),fill=p['sidebar'])
 a=Image.open(ROOT/'assets/brand/nebryx.png').convert('RGBA').resize((50,50),Image.Resampling.LANCZOS);img.paste(a,(18,78),a)
 txt(82,80,'NEBRYX',22,b=True);txt(82,108,'System center',12,p['muted'])
 txt(23,160,'УПРАВЛЕНИЕ',11,p['muted'],True)
 for i,(ic,label) in enumerate(NAV):
  y=191+i*57
  if ic==page:box(12,y-5,234,50,p['soft'],16)
  icon(27,y+9,ic);txt(62,y+8,label,16,b=(ic==page))
 box(16,844,226,88,p['surface'],14);txt(32,858,'Velune OS / Debian 13',14,b=True);txt(32,890,'Локальный режим',12,p['muted'])
 labels=dict(NAV)
 subs={'overview':'Состояние компьютера и быстрые действия','packages':'Один поиск по доступным источникам пакетов','updates':'Проверьте изменения перед установкой','drivers':'Обнаружение оборудования и совместимых пакетов','diagnostics':'Проверки системы без автоматического изменения','history':'Журнал действий и результатов','backup':'Контрольные точки и экспорт конфигураций','settings':'Источники, язык и оформление'}
 title(290,82,labels[page],subs[page]);box(1218,89,190,40,p['raised'],12);txt(1232,101,'Демонстрационные данные',12,p['muted'])
 if page=='overview':
  card(290,169,358,146,'Система','Debian 13','APT · Velune OS','overview')
  card(670,169,358,146,'Видеокарта','GTX 1060','Pascal · 6 ГБ VRAM','gpu')
  card(1050,169,358,146,'Оперативная память','32 ГБ','Пример конфигурации','drivers')
  section(344,'Быстрые действия')
  for i,(ic,n,s) in enumerate([('updates','Проверить обновления','Предварительный список пакетов'),('drivers','Найти драйверы','Проверить PCI ID и ядро'),('diagnostics','Диагностика','Проверить систему и источники')]):
   x=290+i*380;box(x,390,358,152);icon(x+20,410,ic,26);txt(x+20,449,n,19,b=True);txt(x+20,481,s,13,p['muted']);button(x+250,489,90,'Открыть',False)
  section(576,'Источники пакетов')
  row(613,'packages','APT','Debian · настроенные репозитории','Доступен')
  row(695,'packages','Flatpak','Пользовательская область','Доступен')
  row(777,'shield','Состояние системы','Проверка ещё не запускалась','Не проверено','Проверить')
 elif page=='packages':
  box(290,171,1118,52,p['surface']);icon(306,186,'search');txt(344,184,'Поиск по названию или идентификатору...',16,p['muted']);button(1275,176,120,'Найти')
  for i,s in enumerate(['Все источники','APT','Flatpak','Установленные']):box(290+i*176,243,162,40,p['soft'] if i==0 else p['raised']);txt(306+i*176,254,s,13)
  section(307,'Результаты поиска')
  for i,(n,det,st) in enumerate([('Firefox ESR','firefox-esr • APT','Установлен'),('Firefox','org.mozilla.firefox • Flatpak','Доступен'),('Kitty','kitty • APT','Доступен'),('VLC','vlc • APT','Доступен'),('GIMP','org.gimp.GIMP • Flatpak','Доступен')]):row(348+i*83,'packages',n,det,st,'Подробнее' if i==0 else 'Установить')
 elif page=='updates':
  card(290,169,358,146,'Обновления','Проверка','Образец: 8 пакетов','updates');card(670,169,358,146,'Загрузка','85 МБ','Оценка, не обещание','storage');card(1050,169,358,146,'Риск','Низкий','Проверка удалений','shield')
  section(339,'План обновления')
  for i,(n,det) in enumerate([('Firefox ESR','APT • обновление'),('Mesa','APT • обновление'),('Linux headers','APT • проверка совместимости'),('Flatpak runtime','Flathub • user')]):row(379+i*82,'updates',n,det,'В плане')
  box(290,733,1118,94,p['surface']);txt(309,750,'Проверьте список изменений перед подтверждением.',16,b=True);txt(309,782,'Перезагрузка никогда не выполняется автоматически.',13,p['muted']);button(1198,752,191,'Просмотреть план')
 elif page=='drivers':
  card(290,169,540,146,'Обнаруженная видеокарта','GeForce GTX 1060','PCI ID проверяется на реальной машине','gpu');card(852,169,556,146,'Текущий драйвер','Не определён','Сведения будут получены из системы','drivers')
  section(343,'Совместимые варианты')
  row(382,'drivers','NVIDIA 580 (проприетарный)','Только после проверки репозитория и ядра','Кандидат','Детали')
  row(464,'drivers','Nouveau / Mesa','Открытый драйвер из ядра','Вариант','Детали')
  box(290,568,1118,176,p['surface']);icon(312,588,'alert',25);txt(358,590,'Перед установкой',19,b=True);txt(312,634,'Проверка пакетов, headers, Secure Boot, DKMS и конфликтов.',15);txt(312,665,'Никакого смешивания репозиториев Debian и Ubuntu.',14,p['muted']);button(1135,682,252,'Сформировать план')
 elif page=='diagnostics':
  card(290,169,358,146,'Последняя проверка','Не запускалась','Операции только для чтения','diagnostics')
  card(670,169,358,146,'Репозитории','APT + Flatpak','Определить автоматически','network')
  card(1050,169,358,146,'Состояние','Не проверено','Не подменять реальные результаты','shield')
  section(342,'Проверки')
  for i,(ic,n,det) in enumerate([('network','Сеть и репозитории','Доступность, ключи, таймауты'),('lock','Блокировка менеджера пакетов','Проверка процессов, без удаления lock'),('storage','Свободное место','Диски, кэш пакетов'),('drivers','Модули ядра','DKMS, GPU, версия ядра'),('packages','Целостность зависимостей','Проверка базы APT / Pacman')]):row(383+i*82,ic,n,det,'Ожидает','Проверить')
 elif page=='history':
  section(174,'Последние операции')
  for i,(ic,n,det,st) in enumerate([('install','Установка Firefox ESR','APT · пример записи','Успешно'),('updates','Обновление пакетов','APT · пример записи','Успешно'),('drivers','Проверка драйверов','Без изменения системы','Завершено'),('error','Проверка сети','Таймаут подключения','Ошибка'),('backup','Экспорт настроек','JSON · пример записи','Завершено')]):row(222+i*83,ic,n,det,st,'Журнал')
  button(1185,674,223,'Экспорт журнала',False)
 elif page=='backup':
  card(290,169,540,146,'Точка восстановления','Не создана','Снимки только при поддержке ФС','backup');card(852,169,556,146,'Настройки NEBRYX','Экспорт JSON','Не включать пароли и токены','lock')
  section(346,'Безопасные операции')
  row(385,'backup','Создать снимок','Если доступен настроенный Snapper / Timeshift',None,'Подробнее')
  row(467,'packages','Экспорт списка пакетов','Воспроизводимый список, не полный бэкап ОС',None,'Экспорт')
  row(549,'settings','Экспорт конфигурации','Параметры NEBRYX',None,'Экспорт')
  row(631,'history','Восстановление','Предварительный план и подтверждение',None,'Подробнее')
 elif page=='settings':
  section(174,'Внешний вид')
  row(217,'settings','Тема','Системная / тёмная / светлая','Системная','Изменить')
  row(299,'info','Язык','Русский / English','Русский','Изменить')
  section(397,'Источники и безопасность')
  row(438,'packages','APT','Определяется из /etc/os-release','Включён','Детали')
  row(520,'packages','Flatpak','Пользовательская / системная область','Включён','Детали')
  row(602,'lock','Подтверждения','Необратимые операции требуют проверки','Включены','Детали')
  row(684,'terminal','Журнал операций','Отключить секреты и персональные данные','Локально','Открыть')
 txt(290,924,'Предварительный дизайн   •   Все сведения о системе считываются при запуске',12,p['muted'])
 img.save(ROOT/f'mockups/{page}-{variant}.png')
for page,_ in NAV:mock(page)
mock('overview','light')
# Compact asset overview.
im=Image.new('RGB',(1260,660),P['dark']['bg']);d=ImageDraw.Draw(im);d.text((35,25),'NEBRYX 3.0  /  Icon library',font=F(28,True),fill=P['dark']['text'])
for i,n in enumerate(icons):
 x=35+(i%7)*174;y=100+(i//7)*140
 d.rounded_rectangle((x,y,x+155,y+120),16,fill=P['dark']['surface']);a=Image.open(ROOT/f'assets/icons/dark/{n}.png').convert('RGBA').resize((48,48));im.paste(a,(x+54,y+17),a);d.text((x+77,y+87),n,font=F(14),fill=P['dark']['muted'],anchor='mm')
im.save(ROOT/'mockups/icon-library.png')
print('Rendered',len(list(ROOT.rglob('*.png'))),'PNG assets and previews')
