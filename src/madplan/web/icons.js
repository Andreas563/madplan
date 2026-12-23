// An icon for every kind of goods: the everyday list, the stores' products, offers and ingredients.
// The pictures are part of the app, so nothing is fetched from others. Sources and licences:
// icons/LICENSES.txt.
//
// An icon only shows what kind of goods it is. None of them says anything about gluten or allergies:
// that is what the marks beside the name are for. So no icon here may look like an approval, and
// flour, bread, pasta and biscuits keep their own icon whether they are gluten-free or not.
"use strict";

// The order in icons/goods.webp, row by row. Made by scripts/make_goods.js.
const GOODS_COLUMNS = 12;
const GOODS_ICONS = `
  glass-of-milk carton plantmilk yoghurt butter margarine softcheese cheese-wedge egg honey-pot jam spread
  bread baguette-bread bagel croissant flatbread pancakes waffle cookie shortcake cupcake doughnut pretzel
  flour sugar cereal bowl-with-spoon spaghetti cooked-rice steaming-bowl pizza taco burrito falafel dumpling
  oil vinegar ketchup mustard mayo sauce curry pickles paste spice salt stock
  canned-food pot-of-food legumes beans peanuts chestnut seeds olive coconut popcorn chips french-fries
  chocolate-bar candy lollipop ice-cream custard frozen package basket sandwich green-salad sushi
  cut-of-meat mince meat-on-bone bacon hamslice salami sausage pate poultry-leg fish salmon shrimp
  crab oyster squid tofu red-apple pear banana tangerine lemon lime grapes strawberry
  blueberries raspberry cherries plum peach pineapple mango melon watermelon kiwi-fruit pomegranate avocado
  tomato cucumber bell-pepper hot-pepper carrot potato roasted-sweet-potato onion garlic ginger-root leek broccoli
  cauliflower cabbage redcabbage leafy-green eggplant squash pumpkin brown-mushroom ear-of-corn pea-pod asparagus celery
  celeriac beetroot radish parsnip herb coffeebag hot-beverage teacup-without-handle juice beverage-box syrup soda
  fizz water beer-mug red-wine bottle-with-popping-cork cocktail-glass roll-of-paper kitchenroll napkins foil bakingpaper freezerbag
  binbag detergent dishtabs dishsoap cleaner sponge bucket broom gloves soap shampoo hairspray
  hair-pick deodorant toothpaste toothbrush lotion-bottle lipstick razor pads cotton pill adhesive-bandage diaper
  wipes baby-bottle dogfood cat-face candle matches battery light-bulb potted-plant bouquet wrapped-gift cooking
  electric-plug white-wine rose-wine wine cider energy
`.trim().split(/\s+/);

// Grapes and wines that only come in one colour. Rioja and bourgogne come in more, so they say nothing.
const RED_GRAPES = "cabernet sauvignon|cabernet franc|cabernet|merlot|syrah|shiraz|malbec|pinot noir|pinot nero|pinotage|tempranillo|"
  + "sangiovese|primitivo|zinfandel|barbera|nebbiolo|montepulciano|nero d.avola|negroamaro|carm.n.re|grenache|garnacha|mourv.dre|"
  + "gamay|dolcetto|barolo|barbaresco|brunello|amarone|ripasso|valpolicella|chianti|beaujolais";
const WHITE_GRAPES = "sauvignon blanc|pinot (?:grigio|gris|blanc|bianco)|cabernet blanc|chenin blanc|chardonnay|riesling|gew.rztraminer|"
  + "veltliner|viognier|verdejo|albari.o|s.millon|moscato|chablis|vermentino|silvaner|m.ller.thurgau|grauburgunder|weissburgunder";

// The first line that fits decides, so what a thing is comes before what it tastes of. In the
// patterns "_" is the edge of a word.
const GOODS_RULES = [
  // Not to eat. First, as soap may smell of lemon and a candle of vanilla.
  ["dishtabs", "opvasketab|maskinopvask|maskintabs|opvaskekapsl|afspænding|filtersalt|opvaskegel|salt til opvask|mikro tabs"],
  ["dishsoap", "opvaskemiddel|håndopvask|_opvask_"],
  ["sponge", "svamp(e)? til opvask|opvaskesvamp|skuresvamp|karklud|vaskeklud|opvaskebørste|mikrofiberklud|rengøringsklud|grydesvamp|viskestykke"],
  ["detergent", "vaskemid|vaskepulver|vaskekaps|storvask|colorvask|skyllemid|flydende vask|vaskebold|pletfjern|uldvask|finvask"],
  ["cleaner", "rengøring|universalren|toiletrens|afkalk|grundrens|glasrens|afløbsrens|klorin|ovnrens|brun sæbe|sæbespåner|vinduesrens|skurecreme|badeværelsesrens"],
  ["bucket", "_spand_|gulvklud|gulvvask|_moppe?"],
  ["broom", "_kost_|fejebakke|støvsugerpose"],
  ["gloves", "handsker?_"],
  ["binbag", "affaldspose|skraldepose|affaldssæk|bioposer"],
  ["freezerbag", "frysepose|stegepose|madpose|lynlåspose|isterningpose|brødpose"],
  ["bakingpaper", "bagepapir|madpapir|smørrebrødspapir"],
  ["foil", "alufolie|sølvpapir|husholdningsfilm|plastfolie|vita ?wrap|_folie_"],
  ["kitchenroll", "køkkenrulle"],
  ["roll-of-paper", "toiletpapir|toiletrulle|kleenex|lommetørklæde|ansigtsservietter"],
  ["wipes", "vådserviet|babyservietter|renseservietter|wet ?wipes"],
  ["napkins", "serviet"],
  ["candle", "stearinlys|fyrfadslys|kronelys|bloklys|_led.lys|kalenderlys|duftlys|antiklys|lysestage|lyseholder"],
  ["matches", "tændstik|lighter|optænding|briketter|grillkul"],
  ["battery", "batteri"],
  ["light-bulb", "lyspære|led.?pære|_pære (e14|e27|led)|lyskæde|_led_|juletræslys"],
  ["electric-plug", "stikdåse|forgrener|oplade|ladekabel|_kabel_|hårtørrer|glattejern|røgalarm|forlænger"],
  ["wrapped-gift", "^gave|gavepapir|gavesæt|gaveæske|julekugle|julepynt|juleophæng|ornament|guirlande|topstjerne|t\\. ophæng|konfetti|papirshat|_nisse"],
  ["dogfood", "hundefoder|hundemad|hundesnack|hundekiks|hundeposer"],
  ["cat-face", "kattemad|kattefoder|kattegrus|kattesnack"],
  ["diaper", "_ble(er|r)?_|\\w+bleer?_|buksebleer|bleskift"],
  ["baby-bottle", "modermælk|sutteflaske|babygrød|babymos|tilskudsblanding|_sut(ter)?_"],
  ["toothbrush", "tandbørste|tandtråd|mellemrumsbørst|tandstik|børstehoved"],
  ["toothpaste", "tandpasta|mundskyl|tandcreme"],
  ["deodorant", "deodorant|_deo_|deospray|roll.on"],
  ["shampoo", "shampoo|hårbalsam|_balsam_(?!ico)|conditioner|hårkur|shower|brusegel|body ?wash|bodyshampoo|badesæbe"],
  ["hairspray", "hårspray|hårlak|hårskum|hårvoks|hårgel|tørshampoo|voks til hår"],
  ["hair-pick", "hårbørste|hårbøjle|hårelastik|_kam_|hårclips|hårfarve"],
  ["razor", "(?<!ra)barber(?!a_)|skraber(e|blade)?_"],
  ["pads", "hygiejnebind|trusseindlæg|tampon|_bind_|menstruation|inkontinens"],
  ["cotton", "vatpind|vatrondel|_vat_"],
  ["adhesive-bandage", "plaster|_gaze_|førstehjælp"],
  ["soap", "sæbe|håndsprit|ansigtsvask|renseskum|sutterens"],
  ["lipstick", "læbe|mascara|makeup|neglelak|foundation|eau de|parfume_"],
  ["lotion-bottle", "lotion|_hudcreme|dagcreme|natcreme|håndcreme|fodcreme|bodycreme|_salve|solcreme|ansigtscreme|24.timers creme|intensive? .*creme|plejende creme|næsemaske|hudolie|babyolie"],
  ["pill", "vitamin(?! smoothie)|kosttilskud|_piller_|næsespray|panodil|ipren|hovedpine|strepsils|_zyx_|samarin|fiskeolie|omega.?3|livol|mælkesyrebakt|magnesium|halstablet"],
  ["bouquet", "buket|_blomster_|tulipan|_roser_"],
  ["potted-plant", "potteplante|krydderurt i potte|pottemuld|plantejord|gødning|orkid"],

  // Drinks
  ["bottle-with-popping-cork", "champagne|prosecco|_cava_|mousserende|crémant|_bobler_|børne.bobler|spumante|_sekt_|sparkling (wine|white|ros)|(?<!d.)_asti_"],
  ["beer-mug", "_øl_|pilsner|_ipa_|_ale_|weissbier|_porter_|_stout_|frokostøl|juleøl|carlsberg|heineken|guinness|erdinger|brooklyn|tuborg(?!.*(squash|sodavand))|classic øl|hvidtøl"],
  ["cider", "somersby|cider_(?!.?eddike)|breezer|_shaker_|smirnoff ice"],
  ["cocktail-glass", "_gin_|vodka|_rom_|whisky|likør|(?<!sugar)snaps_|akvavit|mojito|cocktail|tequila|aperol|bitter_"],
  ["energy", "energidrik|energishot|energy drink|_monster_|red bull"],
  ["vinegar", "eddike|balsamico|sojasauce|_soja_|tamari(?!nd)|worcester|fiskesauce|østerssauce|teriyaki"],
  // Any wine. Which colour: see wineIcon.
  ["wine", "(?<!_s|vilds)vin_(?!gummi)|_rosevin_|_rosé|_rosato|_rosado|chardonnay|sauvignon|riesling|pinot|merlot|syrah|shiraz|barolo|chablis|amarone|ripasso|brunello|bourgogne|gewurz|rioja|gran reserva|grand? cru|1er cru|gløgg|portvin|villages|c.tes du|gew.rz|" + RED_GRAPES + "|" + WHITE_GRAPES],
  ["coffeebag", "kaffebønner|formalet kaffe|filterkaffe|instant ?kaffe|_kaffe_|kaffekaps|lavazza|qualit. (oro|rossa)|oro quality|mocca|merrild|gevalia|colombia|mellemristet|decaf|barista perfetto|malet kaffe|caff. crema classico"],
  ["roll-of-paper", "kaffefilt"],
  ["hot-beverage", "caff.\\b|caff. |cappuccino|_latte_|iskaffe|espresso|kakao(?!pulver)|cocio"],
  ["teacup-without-handle", "_te_|\\w+(?<!pa)te_(?=.*brev)|tebreve|earl grey|english breakfast|_chai_|matcha|kamille|chamomile|rooibos|three (mint|ginger)|lemon & ginger|lemongrass & ginger|night time|morning berry|yerba|peppermint"],
  ["soda", "cola|pepsi|fritz.kola"],
  ["fizz", "sodavand|fanta|sprite|faxe kondi|squash (sukkerfri|sport|fersken)|tuborg squash|schweppes|læskedrik|tonic|lemonade|frugtbrus|ginger beer|ginger ale"],
  ["water", "danskvand|kildevand|mineralvand|ramlösa|_vand_(?!melon)|sodastream"],
  ["plantmilk", "havredrik|sojadrik|soyadrik|mandeldrik|risdrik|havremælk|mandelmælk|sojamælk|kokosdrik|plantedrik"],
  ["syrup", "(?<!ahorn)(?<!lys )(?<!mørk )saftevand|_saft_|hyldeblomstdrik|_drik_|juicedrik|\\w+drik_|koncentreret saft"],
  ["juice", "juice|nektar_|most_|smoothie|ingefærshot"],

  // What it is made into comes before what it is made of.
  ["ice-cream", "_is_|flødeis|vaniljeis|isvaffel|ispind|_iskage|sorbet"],
  ["chips", "chips|franske kartofler|flæskesvær|peanutringe|ostepops|nachos"],
  ["popcorn", "popcorn"],
  ["french-fries", "pommes frites(?! dressing)|_fritter|_røsti"],
  ["lollipop", "slikkepind"],
  ["candy", "slik_|vingummi|lakrids_|bolsje|_karamel|karamelkugler|tyggegummi|_pastil|skumfidus|matador ?mix|marcipan|nougat_(?!sauce)|krymmel|pynteglasur|_sukat|lakridspulver|guldstøv"],
  ["shortcake", "kage(?!udstik)|_tærte(?!bund)|brownie|roulade|lagkage"],
  ["cupcake", "muffin|cupcake"],
  ["doughnut", "donut|doughnut|berliner"],
  ["custard", "risalamande|budding|dessert|fromage|_mousse|panna cotta|koldskål|vaniljecreme|gelatine|husblas|flødeskum_"],
  ["spread", "chokopålæg|peanut ?butter|jordnøddesmør|nutella|nougatcreme|pistaciecreme|smørepålæg med chokolade|tahin|mandelsmør|chokoladepålæg"],
  ["jam", "marmelade(?!.*skyr)|syltetøj|kirsebærsauce|tranebærsauce|gelé|kompot|_grød med"],
  ["honey-pot", "honning|ahornsirup|_sirup|agave"],
  ["cookie", "kiks_|småkage|cookie|digestive|havregrynskugle|kammerjunker|biscuit|pebernød|vaniljekranse|knækbrød"],
  ["waffle", "vafler|vaffel"],
  ["pancakes", "pandekage"],
  ["pretzel", "saltstæng|pretzel|grissini"],
  ["pizza", "pizza(?!.?sauce|.?kryd)|pinsa"],
  ["flatbread", "tortilla|pitabrød|fladbrød|_naan|_wraps?_|filodej|butterdej|foccacia|focaccia|madpandekage|tærtebund|tærtedej|rispapir"],
  ["taco", "taco(?!.*(kryd|øko))"],
  ["burrito", "burrito|kebab(?!.*sauce)|_durum"],
  ["bagel", "burgerboll|_boller?_|(?<!kød|fiske|mel)boller_|_bagels?_|hotdogbrød|pølsebrød|_buns?_|fastelavnsboll"],
  ["croissant", "croissant|wienerbrød|krustade"],
  ["baguette-bread", "baguette|flute|_ciabatta|ciappa|bruschetta|crouton"],
  ["bread", "brød(?!.?(krydd|dej))|_toast_|_rasp_|rugbrøds|_surdej"],
  ["cereal", "cornflakes|morgenmad|mysli|müsli|granola|cheerios|havrefras|guldkorn|frosties|rugfras"],
  ["bowl-with-spoon", "havregryn|_grød_|øllebrød|havreflager|rugflager|_gryn_|grødris|klid|polenta|bulgur|couscous|quinoa|perlebyg|perlespelt"],
  ["flour", "mel_|melblanding|bagepulver|gær_|natron|stivelse|bageblanding|kageblanding|jævning"],
  ["sugar", "sukker(?!ært|fri)|farin_|sødemiddel|_stevia|melis|sødetablet"],
  ["steaming-bowl", "nudl|noodle|ramen"],
  ["spaghetti", "pasta(?!.?(sauce|sovs))(?<!karrypasta)(?<!tamarindpasta)|spaghetti|lasagne|penne|fusilli|makaroni|tagliatelle|gnocchi|ravioli|tortellini"],
  ["falafel", "falafel|kødbolle|fiskefrikadelle|frikadelle|fiskeboller|melboller|hvidløgsbolle"],
  ["dumpling", "dumpling|gyoza|forårsrulle|samosa"],
  ["sushi", "sushi(?!ris)|_nori"],
  ["green-salad", "coleslaw|pastasalat|kartoffelsalat|færdigsalat"],
  ["sandwich", "sandwich|smørrebrød"],
  ["pot-of-food", "suppe|færdigret|gryderet|_ret_|simreret|biksemad"],
  ["stock", "bouillon|_fond_|_dashi"],
  ["mayo", "mayo|remoulade|aioli"],
  ["ketchup", "ketchup|barbecue ?sauce|bbq.?sauce|sriracha|sambal|chilisauce|tomatsalsa|_salsa"],
  ["mustard", "sennep"],
  ["paste", "tomatpur|kaviar_|torskerogn på tube|wasabi"],
  ["sauce", "pastasauce|pastasovs|pizzasauce|pizza topping|tomatsauce|passata"],
  ["curry", "karrypasta|curry ?paste|tamarindpasta|_miso_|pesto|tapenade|hummus|_haydari|_dip_|guacamole|glaze"],
  ["mayo", "dressing|sauce|sovs|tzatziki"],
  ["pickles", "syltede|asier|agurkesalat|drueagurk|agurkeskiver|agurkespyd|kapers|_i glas|surkål|sauerkraut|kimchi|artiskok|soltørrede|semidried|marinerede peberfrugt|fyldte peberfrugt"],
  ["coconut", "kokos(?!olie)"],
  ["canned-food", "hakkede tomater|flåede tomater|på dåse|_tun_|makrel i|sardin|ansjos|kondenseret mælk|bambusskud"],
  ["oil", "olie_"],
  ["olive", "oliven(?!olie)"],

  // Meat and fish
  ["mince", "hakket (okse|kalv|svin|gris|kylling|lam|kød)|hakkekød|fars_|burgerbøf|hakkebøf|shawarma hack|_plantefars"],
  ["bacon", "bacon|stegeflæsk|pancetta"],
  ["salami", "salami|chorizo|pepperoni|spegepølse"],
  ["hamslice", "hamburgerryg|skinke|pålæg|rullepølse|saltkød|kalkunbryst i skiver|_mortadella|_serrano|_prosciutto"],
  ["pate", "leverpostej|paté|postej"],
  ["sausage", "pølse|medister|bratwurst|frankfurter"],
  ["salmon", "laks|ørred"],
  ["shrimp", "reje|scampi"],
  ["crab", "krabbe|hummer(?!us)|jomfruhummer"],
  ["oyster", "musling|østers"],
  ["squid", "blæksprutte|calamari"],
  ["fish", "fisk|torsk|sejfilet|rødspætte|sild|makrel|kipper|_tun|kuller|_sej_|_rogn|pangasius|tilapia"],
  ["poultry-leg", "kylling|kalkun|_and_|andebryst|andelår|_høne|poussin|hønse|andefedt"],
  ["meat-on-bone", "spareribs|lammekølle|culotte|flæskesteg|kam_|revelsben|_kotelet"],
  ["cut-of-meat", "okse|kalve|svin|gris|lamme?|bøf|_steg_|mørbrad|entrecote|roastbeef|nakkefilet|ribeye|_kød"],
  ["tofu", "tofu|tempeh|paneer"],

  // Dairy and eggs
  ["egg", "æg_|æggestand|æggehvid|æggeblomm|æg str|skrabeæg|frilandsæg"],
  ["softcheese", "flødeost|smøreost|hytteost|ricotta|mascarpone|philadelphia|rygeost|kvark"],
  ["cheese-wedge", "ost_|\\w+ost_|cheddar|mozzarella|parmesan|parmigiano|grana padano|emmentaler|gouda|havarti|danbo|_brie|brie_|camembert|_feta|salatost|halloumi|comté|skiveost|revet ost"],
  ["yoghurt", "yoghurt|_skyr|creme fraiche|a38|ymer|cremefine|soyaprodukt|tykmælk|kokosprodukt|_kefir"],
  ["carton", "fløde|kærnemælk"],
  ["glass-of-milk", "mælk(?!e)"],
  ["margarine", "margarine|kærgården|smørbar|bakkedal|plantefedt"],
  ["butter", "smør_"],
  ["chocolate-bar", "chokolade|kakaopulver|_kakao"],

  // Dry goods and spices
  ["legumes", "linser|kikært|kidneybønner|_bønner,|hvide bønner|sorte bønner|brune bønner|flækært|bønnemix"],
  ["cooked-rice", "ris_"],
  ["peanuts", "jordnød|peanut"],
  ["chestnut", "(?<!muskat)nød(der)?_|mandler|mandel_|cashew|pistacie|kastanje|valnød|hasselnød|nøddemix|flager af mandel"],
  ["grapes", "rosin|korender"],
  ["seeds", "kerner_|frø_|sesam|chiafrø|hørfrø|solsikkeker"],
  ["garlic", "hvidløg"],
  ["salt", "salt_|_salt|\\w+salt_"],
  ["spice", "peber_|peber \\(|pebermix|krydder|kanel|karry|paprika|spidskommen|_kommen|kardemomme|allehånde|muskat|nelliker|stjerneanis|safran|sumak|garam masala|_rub_|\\w*rub_|five spice|ras el hanout|herbes|vanilje|chilipulver|chiliflager|\\(flager\\)|stødt|gurkemeje|laurbær|_shawarma|_anis"],

  // Fruit and vegetables
  ["roasted-sweet-potato", "søde? kartof"],
  ["potato", "kartof"],
  ["tomato", "tomat"],
  ["cucumber", "agurk"],
  ["bell-pepper", "peberfrugt|snackpeber"],
  ["hot-pepper", "chili|jalape"],
  ["radish", "radise"],
  ["parsnip", "pastinak|persillerod|peberrod|majroe"],
  ["carrot", "gulerod|gulerødder|rodfrugt|suppeurt"],
  ["leek", "porre|forårsløg|_purløg"],
  ["onion", "løg_|løg |skalotteløg"],
  ["ginger-root", "ingefær|galanga"],
  ["celeriac", "knoldselleri|selleriknold|jordskok"],
  ["celery", "selleri|fennikel|rabarber"],
  ["asparagus", "asparges|citrongræs"],
  ["beetroot", "rødbede|_beder"],
  ["broccoli", "broccoli"],
  ["cauliflower", "blomkål"],
  ["redcabbage", "rødkål"],
  ["cabbage", "spidskål|hvidkål|kinakål|rosenkål|savoykål|_kål"],
  ["leafy-green", "salat|spinat|bønnespirer|grønkål|rucola|pak choi|_mangold|_bladbede|babyleaf"],
  ["eggplant", "aubergine"],
  ["squash", "squash|courgette|okra"],
  ["pumpkin", "græskar|butternut|hokkaido"],
  ["brown-mushroom", "champignon|svampe|kantarel|portobello|shiitake"],
  ["ear-of-corn", "majs"],
  ["pea-pod", "ært|sugarsnap|edamame|grønne bønner|haricot"],
  ["beans", "bønne"],
  ["herb", "persille|basilikum|_dild|koriander|timian|rosmarin|oregano|mynte|salvie|purløg|estragon|_urter|krydderurt|karse"],
  ["lime", "_lime"],
  ["lemon", "citron"],
  ["tangerine", "appelsin|klementin|mandarin|grapefrugt|_blodappelsin"],
  ["pomegranate", "granatæble"],
  ["red-apple", "æble"],
  ["pear", "pære"],
  ["banana", "banan"],
  ["grapes", "vindrue|_druer"],
  ["strawberry", "jordbær"],
  ["raspberry", "hindbær|brombær"],
  ["blueberries", "blåbær|solbær|frosne bær|bærmix"],
  ["cherries", "kirsebær|tranebær|ribs_"],
  ["plum", "blomme|sveske|dadler|_figen|figner|tørret frugt"],
  ["peach", "fersken|nektarin|abrikos"],
  ["pineapple", "ananas"],
  ["mango", "mango|papaya|passionsfrugt"],
  ["watermelon", "vandmelon"],
  ["melon", "melon"],
  ["kiwi-fruit", "kiwi"],
  ["avocado", "avocado"],
  ["cooking", "_pande_|_gryde_|køkkenredskab"],
];

// When no word is known: the store's aisle. Then a plain basket.
const AISLE_ICONS = [
  ["wrapped-gift", "legetøj|gave|jul|fest"],
  ["frozen", "frost|frys"],
  ["cut-of-meat", "kød|slagter"],
  ["fish", "fisk"],
  ["leafy-green", "frugt|grønt"],
  ["cheese-wedge", "mejeri|_køl|ost"],
  ["bread", "brød|bageri"],
  ["candy", "slik|snack|chips"],
  ["beverage-box", "øl/vin"], // on that shelf only the name can say which
  ["wine", "vin_|rosé"],
  ["cocktail-glass", "spiritus"],
  ["beverage-box", "drikke"],
  ["diaper", "baby|børn"],
  ["dogfood", "dyr"],
  ["lotion-bottle", "pleje|helse|skønhed"],
  ["cleaner", "rengøring"],
  ["package", "husholdning"],
  ["canned-food", "kolonial"],
];

/** Lower case with a, e and o for the Danish letters, as the edge of a word is only known for a-z. */
const plainText = (s) => String(s || "").toLowerCase().replace(/æ/g, "ae").replace(/ø/g, "oe").replace(/å/g, "aa");
const iconRules = (rules) => rules.map(([icon, words]) => [icon, new RegExp(plainText(words).replace(/_/g, "\\b"))]);
const NAME_RULES = iconRules(GOODS_RULES);
const AISLE_RULES = iconRules(AISLE_ICONS);
const iconCache = new Map();

/** The colour of a wine, from what is written. "wine" when it does not say, or says two things: never a guess. */
function wineIcon(text) {
  let t = text.normalize("NFD").replace(/[\u0300-\u036f]/g, "");
  if (/\brose(vin)?\b|\brosato\b|\brosado\b|\bblush\b|white zinfandel/.test(t)) return "rose-wine";
  // White wine from dark grapes.
  if (/blanc de noirs?\b/.test(t)) return "white-wine";
  // The white kind of a dark grape: "Tempranillo blanco", "Grenache blanc". Not "Cabernet, Sauvignon blanc".
  t = t.replace(WHITE_KIND, " hvidvin ");
  let red = false, white = false;
  t = t.replace(WHITE_WINE, () => { white = true; return " "; });
  t = t.replace(RED_WINE, () => { red = true; return " "; });
  return red === white ? "wine" : red ? "red-wine" : "white-wine";
}
const WHITE_KIND = new RegExp(`\\b(?:tempranillo|grenache|garnacha|merlot|malbec|pinot noir) (?:blanco?|bianco)\\b`, "g");
const WHITE_WINE = new RegExp(`${WHITE_GRAPES}|\\b(?:hvidvin|blanc|blanco|bianco|white wine|white blend)\\b`, "g");
const RED_WINE = new RegExp(`${RED_GRAPES}|\\b(?:roedvin|rouge|rosso|tinto|red wine|red blend)\\b`, "g");

// What the server says a drink is (drink_words.Look). It has read the store's shelf and small print,
// so it goes before the name: "Santa Rita 120" says nothing.
const DRINK_ICONS = {
  beer: "beer-mug", soda: "fizz", cola: "soda", water: "water", juice: "juice", cordial: "syrup", red: "red-wine",
  white: "white-wine", rose: "rose-wine", bubbles: "bottle-with-popping-cork", cider: "cider", energy: "energy",
};

/** Which icon a good gets: what the server says the drink is, else its name and, if the name says nothing, the store's aisle. */
function goodsIconName(name, aisle = "", drink = null) {
  if (Object.hasOwn(DRINK_ICONS, drink || "")) return DRINK_ICONS[drink];
  const key = `${name}|${aisle}`;
  if (!iconCache.has(key)) {
    const text = plainText(name).replace(/\b(oeko|glutenfrit?)\b\.?/g, " ").replace(/\s+/g, " ").trim();
    // "Tun i olie" is tuna, and "Smør m. havsalt" is butter.
    const head = text.split(/ (?:i|med|m\.?|til|t\.|fra|u\.|uden) | [mu]\/|, /)[0];
    const by = (rules, t) => rules.find(([, words]) => words.test(t))?.[0];
    if (iconCache.size > 3000) iconCache.clear();
    let icon = by(NAME_RULES, head) || by(NAME_RULES, text) || by(AISLE_RULES, plainText(aisle)) || "basket";
    if (icon === "wine") icon = wineIcon(text);
    if (icon === "wine") icon = wineIcon(plainText(aisle));
    iconCache.set(key, icon);
  }
  return iconCache.get(key);
}

/** The icon beside a good's name. Only a picture: the name says it all to a screen reader. */
function goodsIcon(name, aisle = "", size = "", drink = knownDrink(name)) {
  const n = GOODS_ICONS.indexOf(goodsIconName(name, aisle, drink));
  const rows = Math.ceil(GOODS_ICONS.length / GOODS_COLUMNS);
  const at = (i, count) => ((i / (count - 1)) * 100).toFixed(3);
  return `<i class="goods-pic ${size}" aria-hidden="true" style="background-position:${at(n % GOODS_COLUMNS, GOODS_COLUMNS)}% ${at(Math.floor(n / GOODS_COLUMNS), rows)}%"></i>`;
}
