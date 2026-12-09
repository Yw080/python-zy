"""商品描述中文化。

UCI Online Retail II 的 ``Description`` 是英国批发商的英文货名（大量缩写与拼写错误），
界面里直接展示会中英混杂。这里做**规则化翻译**而不是逐条人工命名：

1. 先按 ``PHRASES`` 匹配多词短语（如 ``T-LIGHT HOLDER`` → 茶蜡烛台），命中即整体替换；
2. 剩下的单词按 ``TOKENS`` 逐词翻译（颜色、材质、纹样、器型）；
3. 仍不认识的词保留英文，宁可露出原文，也不臆造出一个看不懂的中文名；
4. 数字与 ``SET/5``、``PACK OF 72`` 这类数量词按中文习惯补齐量词。

接口：
- ``zh_desc(desc)``：把一条英文描述译成中文；
- ``zh_sku(code, desc)``：优先取 ``NAME_ZH`` 里人工校对过的名字，否则回退 ``zh_desc``。
"""

from __future__ import annotations

import re

# ---------------------------------------------------------------- 人工校对的整条货名
# 只收全周期销售额最高的那批 SKU（单品下钻下拉框默认看到的就是这些），
# 保证首屏读起来是自然的中文商品名，而不是机器拼接。
NAME_ZH: dict[str, str] = {
    "22423": "三层蛋糕架（摄政纹）",
    "85123A": "白色心形悬挂茶蜡烛台",
    "23843": "纸艺手工套装（小鸟）",
    "47566": "派对彩旗",
    "85099B": "红色白点大号纸袋",
    "84879": "混色小鸟挂饰",
    "22086": "纸链手工套装（50 年代圣诞）",
    "79321": "辣椒造型串灯",
    "23166": "中号陶瓷密封储物罐",
    "84347": "旋转银色天使茶蜡烛台",
    "21137": "黑色唱片封套相框",
    "85099F": "草莓图案大号纸袋",
    "23582": "红色复古蕾丝纸垫图案大号纸袋",
    "23203": "复古蕾丝纸垫图案大号纸袋",
    "23084": "兔子小夜灯",
    "22114": "热水袋（茶与慰藉）",
    "82484": "黑色木框留言板（白色做旧）",
    "21931": "大号收纳纸袋（苏琪系列）",
    "22910": "纸链手工套装（复古圣诞）",
    "22112": "巧克力色热水袋",
    "21621": "复古米字旗彩旗",
    "85099C": "巴洛克黑白大号纸袋",
    "15056N": "爱德华风阳伞（原色）",
    "22411": "复古红色佩斯利大号购物袋",
    "22470": "大号柳编心形挂饰",
    "22189": "奶油色心形卡片夹",
    "22178": "维多利亚风玻璃悬挂茶蜡烛台",
    "21623": "复古米字旗留言板",
    "22111": "苏格兰梗热水袋",
    "21733": "红色悬挂心形茶蜡烛台",
    "22469": "小号柳编心形挂饰",
    "22386": "粉色波点大号纸袋",
    "21929": "粉色复古佩斯利大号纸袋",
    "21843": "红色复古斑点蛋糕架",
    "21731": "红色蘑菇 LED 小夜灯",
    "21232": "草莓陶瓷首饰盒",
    "22457": "天然石板心形留言板",
    "15056BL": "爱德华风阳伞（黑色）",
    "21754": "家居积木字母摆件",
    "84029E": "红色毛绒热水袋套（白色心形）",
    "21181": "「仅限一人」金属标牌",
    "20727": "午餐袋（黑色骷髅）",
    "22138": "烘焙套装 9 件（复古斑点）",
    "22326": "圆形零食盒 4 件套（林地动物）",
    "21915": "红色口琴（带盒）",
    "82494L": "木相框（复古白）",
    "22197": "小号爆米花桶",
    "84078A": "白色复古收纳盒 4 件套",
    "21175": "「金汤力轻饮」金属标牌",
    "71477": "彩色玻璃星形茶蜡烛台",
    "48138": "米字旗门口地垫",
    "22355": "夏洛特纸袋（苏琪设计）",
    "20728": "午餐袋（蓝色小汽车）",
    "23298": "圆点彩旗",
    "82482": "木相框（白色）",
    "20725": "午餐袋（红色复古斑点）",
    "20713": "大号纸袋（猫头鹰）",
    "22328": "圆形零食盒 4 件套（水果）",
    "22960": "果酱制作套装（含玻璃罐）",
    "22502": "小号藤编野餐篮",
    "48194": "心形门口地垫",
    "85066": "奶油色心形小铁盒",
    "84598": "字母熨烫布贴（男孩款）",
    "84997B": "红色迷你圆点餐具 3 件套",
    "84997A": "绿色迷你圆点餐具 3 件套",
    "22087": "白色蕾丝纸链彩旗",
    "22113": "灰色心形热水袋",
    "22064": "粉色甜甜圈首饰罐",
    "21734": "小号玛拉喀什灯笼（带杆）",
    "21914": "蓝色口琴（带盒）",
    "85183B": "花卉图案废纸篓（查理与洛拉）",
}

# ---------------------------------------------------------------- 多词短语（顺序靠前的优先）
PHRASES: tuple[tuple[str, str], ...] = (
    ("T-LIGHT HLDR", "茶蜡烛台"),
    ("T-LIGHT HOLDER", "茶蜡烛台"),
    ("HOT WATER BOTTLE", "热水袋"),
    ("PAPER CHAIN KIT", "纸链手工套装"),
    ("JUMBO STORAGE BAG", "大号收纳袋"),
    ("JUMBO SHOPPER", "大号购物袋"),
    ("JUMBO BAG", "大号纸袋"),
    ("CAKESTAND", "蛋糕架"),
    ("CAKE STAND", "蛋糕架"),
    ("ALARM CLOCK", "闹钟"),
    ("KITCHEN SCALES", "厨房秤"),
    ("COIR DOORMAT", "椰棕地垫"),
    ("DOOR MAT", "门口地垫"),
    ("DOORMAT", "门口地垫"),
    ("NIGHT LIGHT", "小夜灯"),
    ("LUNCH BOX", "午餐盒"),
    ("LUNCHBOX", "午餐盒"),
    ("LUNCH BAG", "午餐袋"),
    ("SNACK BOXES", "零食盒"),
    ("SNACK BOX", "零食盒"),
    ("PLASTERS IN TIN", "铁盒创可贴"),
    ("MEMO BOARD", "留言板"),
    ("MEMOBOARD", "留言板"),
    ("PAPER CRAFT", "纸艺手工"),
    ("POPCORN HOLDER", "爆米花桶"),
    ("POPCORN HOLDER , SMALL", "小号爆米花桶"),
    ("TEA TOWELS", "茶巾"),
    ("TEA TOWEL", "茶巾"),
    ("CAKE CASES", "蛋糕纸托"),
    ("CAKE CASE", "蛋糕纸托"),
    ("CAKE TINS", "蛋糕铁罐"),
    ("CAKE TIN", "蛋糕铁罐"),
    ("BISCUIT TIN", "饼干罐"),
    ("TRINKET BOX", "首饰盒"),
    ("TRINKET POT", "首饰罐"),
    ("TEACUP AND SAUCER", "茶杯茶碟"),
    ("TOTE BAG", "帆布托特包"),
    ("MEMO BOARD COTTAGE DESIGN", "留言板（乡村小屋）"),
    ("RECORD COVER FRAME", "唱片封套相框"),
    ("HAND WARMER", "暖手宝"),
    ("CHRISTMAS LIGHTS", "圣诞灯串"),
    ("RUSSIAN DOLL", "俄罗斯套娃"),
    ("WATER BOTTLE", "水瓶"),
    ("CUTLERY SET", "餐具套装"),
    ("GIFT TAGS", "礼品标签"),
    ("KEEP CALM AND COME IN", "保持冷静 请进"),
    ("TEA AND SYMPATHY", "茶与慰藉"),
    ("UNION JACK", "米字旗"),
    ("UNION FLAG", "米字旗"),
    ("ANTIQUE SILVER", "复古银色"),
    ("FAIRY CAKE", "仙女蛋糕"),
    ("BAKING SET", "烘焙套装"),
    ("JAM MAKING SET", "果酱制作套装"),
    ("GUMBALL COAT RACK", "口香糖机造型衣帽架"),
    ("LUNCHBOX WITH CUTLERY", "带餐具午餐盒"),
    ("LUNCH BOX WITH CUTLERY", "带餐具午餐盒"),
    ("IN GIFT BOX", "礼盒装"),
    ("KEEP CALM", "保持冷静"),
    ("TEA TIME", "下午茶"),
    ("FAIRY CAKE", "仙女蛋糕"),
    ("PICK UP STICKS", "挑棒游戏"),
    ("CAST IRON", "铸铁"),
)

# 短语按长度倒序，保证更具体的先匹配
_PHRASE_ORDER: tuple[tuple[str, str], ...] = tuple(
    sorted(PHRASES, key=lambda item: len(item[0]), reverse=True)
)

# ---------------------------------------------------------------- 单词词表
TOKENS: dict[str, str] = {
    # 颜色
    "RED": "红色", "BLUE": "蓝色", "PINK": "粉色", "WHITE": "白色", "BLACK": "黑色",
    "GREEN": "绿色", "IVORY": "象牙白", "CREAM": "奶油色", "MINT": "薄荷绿",
    "FAWN": "浅黄褐", "PURPLE": "紫色", "SILVER": "银色", "GOLD": "金色",
    "CHOCOLATE": "巧克力色", "NATURAL": "原色", "ASSORTED": "混色", "MIXED": "混色",
    "COLOUR": "色", "COLOURS": "色",
    # 纹样 / 风格
    "SPOTTY": "斑点", "SPOTS": "斑点", "SPOT": "斑点", "POLKADOT": "波点",
    "DOT": "圆点", "DOTS": "圆点", "PAISLEY": "佩斯利", "RETROSPOT": "复古斑点",
    "RETRO": "复古", "VINTAGE": "复古", "BAROQUE": "巴洛克", "RUSTIC": "田园风",
    "EDWARDIAN": "爱德华风", "VICTORIAN": "维多利亚风", "REGENCY": "摄政纹",
    "ANTIQUE": "做旧", "FLORAL": "花卉", "FLOWER": "花朵", "ROSE": "玫瑰",
    "ROSES": "玫瑰", "STRAWBERRY": "草莓", "STRAWBERY": "草莓", "HEART": "心形",
    "STAR": "星形", "BIRD": "小鸟", "BIRDY": "小鸟", "BIRDIE": "小鸟",
    "OWL": "猫头鹰", "OWLS": "猫头鹰", "RABBIT": "兔子", "DOG": "小狗",
    "SCOTTIE": "苏格兰梗", "SCOTTY": "苏格兰梗", "CAT": "猫", "REINDEER": "驯鹿",
    "TOADSTOOL": "蘑菇", "CHILLI": "辣椒", "SKULL": "骷髅", "FRUITS": "水果",
    "WOODLAND": "林地", "SPACEBOY": "太空男孩", "STRONGMAN": "大力士",
    "CIRCUS": "马戏团", "PARADE": "游行", "ANIMALS": "动物", "ALPHABET": "字母",
    "CHRISTMAS": "圣诞", "EASTER": "复活节", "PARTY": "派对", "LOVE": "爱心",
    "MAGIC": "魔术", "SUKI": "苏琪", "CHARLOTTE": "夏洛特", "SUMMER": "夏日",
    # 器型 / 品类
    "HOLDER": "托架", "HLDR": "托架", "FRAME": "相框", "BOX": "盒", "BOXES": "盒",
    "JAR": "罐", "JARS": "罐", "TIN": "铁罐", "TINS": "铁罐", "BOWL": "碗",
    "BOWLS": "碗", "PLATE": "盘", "PLATES": "盘", "MUG": "马克杯", "CUP": "杯",
    "JUG": "水壶", "TEAPOT": "茶壶", "TEACUP": "茶杯", "SAUCER": "茶碟",
    "SUGAR": "糖罐", "COFFEE": "咖啡", "TEA": "茶", "TEATIME": "下午茶",
    "BOTTLE": "瓶", "HOTTIE": "热水袋套", "CUSHION": "靠垫", "TOWEL": "毛巾",
    "TOWELS": "毛巾", "NAPKINS": "餐巾纸", "DOILY": "蕾丝纸垫", "DOILIES": "蕾丝纸垫",
    "DOILEY": "蕾丝纸垫", "BUNTING": "彩旗", "GARLAND": "花环", "ORNAMENT": "挂饰",
    "DECORATION": "装饰", "CANDLE": "蜡烛", "CANDLES": "蜡烛", "LIGHT": "灯",
    "LIGHTS": "串灯", "LAMP": "台灯", "CLOCK": "钟", "MIRROR": "镜子",
    "SIGN": "标牌", "CARD": "卡片", "CARDS": "卡片", "WRAP": "包装纸",
    "RIBBON": "丝带", "RIBBONS": "丝带", "TAGS": "标签", "TAG": "标签",
    "BAG": "纸袋", "SHOPPER": "购物袋", "BASKET": "篮子", "TRAY": "托盘",
    "DISH": "碟", "POT": "罐", "RACK": "架", "HOOK": "挂钩", "HANGER": "挂钩",
    "STAND": "支架", "SCALES": "秤", "PARASOL": "阳伞", "UMBRELLA": "雨伞",
    "FAN": "折扇", "HARMONICA": "口琴", "TRINKET": "首饰", "CHARM": "挂件",
    "BEAD": "串珠", "NECKLACE": "项链", "BRACELET": "手链", "EARRINGS": "耳环",
    "RING": "戒指", "PURSE": "钱包", "APRON": "围裙", "MAT": "地垫",
    "DOORMAT": "地垫", "TILE": "瓷砖", "COASTER": "杯垫", "STICKER": "贴纸",
    "KIT": "套装", "SET": "套装", "PIECE": "件", "PC": "件", "PACK": "装",
    "DOLL": "娃娃", "DOLLY": "娃娃", "GIRL": "女孩", "BOY": "男孩",
    "PLASTERS": "创可贴", "CRAFT": "手工", "PAINT": "颜料", "BOARD": "板",
    "TOTE": "托特包", "SHOPPING": "购物",
    # 材质 / 工艺
    "GLASS": "玻璃", "CERAMIC": "陶瓷", "WOOD": "木质", "WOODEN": "木质",
    "COTTON": "棉质", "SILK": "丝绸", "ENAMEL": "珐琅", "METAL": "金属",
    "ZINC": "锌合金", "CRYSTAL": "水晶", "DIAMANTE": "水钻", "WICKER": "柳编",
    "COIR": "椰棕", "PAPER": "纸质", "SLATE": "石板", "FLANNEL": "绒布",
    "WOOLLY": "毛绒", "LACE": "蕾丝", "PORCELAIN": "瓷器", "STONEWARE": "粗陶",
    # 修饰
    "JUMBO": "大号", "LARGE": "大号", "MEDIUM": "中号", "SMALL": "小号",
    "MINI": "迷你", "LITTLE": "小", "BIG": "大号", "TALL": "高款",
    "HANGING": "挂饰", "ROTATING": "旋转", "STACKING": "套叠", "ROUND": "圆形",
    "SQUARE": "方形", "LID": "带盖", "LIDDED": "带盖", "PRINTED": "印花",
    "ENGRAVED": "雕刻", "ETCHED": "蚀刻", "FINISH": "饰面", "DESIGN": "设计",
    "PATTERN": "图案", "PATTERNS": "图案", "TRADITIONAL": "传统", "RUFFLED": "荷叶边",
    "PANTRY": "食品柜", "KITCHEN": "厨房", "GARDEN": "花园", "HOME": "家居",
    "STORAGE": "收纳", "GIFT": "礼品", "HAND": "手", "WARMER": "暖手宝",
    "HOT": "保温", "COLD": "冷藏", "SPORT": "运动", "BIRTHDAY": "生日",
    "WEDDING": "婚礼", "SUMMER": "夏日", "WINTER": "冬日", "SPRING": "春日",
    "BAKELIKE": "电木壳", "BAKELITE": "电木壳", "COTTAGE": "乡村小屋",
    "PARK": "公园", "NUMBER": "数字", "WORD": "字母", "BLOCK": "积木",
    "TIER": "层", "PIECES": "件", "OF": "", "WITH": "", "AND": "", "THE": "",
    "IN": "", "S": "", "T": "", "COM": "",
    # 补漏：常见货名里的名词与设计名
    "FAIRY": "仙女", "TIME": "时光", "CASE": "盒", "CASES": "小盒",
    "CAKES": "蛋糕", "CAKE": "蛋糕", "APPLE": "苹果", "APPLES": "苹果",
    "LEAF": "树叶", "DECOUPAGE": "剪贴画", "TIER": "层",
    "PEARS": "梨", "PEAR": "梨", "CHILDS": "儿童", "BREAKFAST": "早餐",
    "LONDON": "伦敦", "I": "", "LUNCHBAG": "午餐袋", "GREY": "灰色",
    "DOUGHNUT": "甜甜圈", "LANTERN": "灯笼", "WASTEPAPER": "废纸", "BIN": "篓",
    # 节庆与手工类（圣诞节庆 / 文具手工两个品类窗口里高频）
    "BALL": "球", "BALLS": "球", "ADVENT": "降临历", "CALENDAR": "日历",
    "FELT": "毛毡", "FELTCRAFT": "毛毡手工", "TOILET": "卫生", "ROLL": "卷",
    "TOILETROLL": "卫生纸", "GINGHAM": "格纹", "SACK": "布袋", "HAPPY": "快乐",
    "BIRTHDAY": "生日", "FRIENDS": "朋友", "SEWING": "缝纫", "SNAP": "快照",
    "HANDBAG": "手提包", "CARDGAME": "纸牌", "GAME": "游戏", "EMPIRE": "帝国",
    "PATCH": "布贴", "PATCHES": "布贴", "IRON": "熨烫", "ON": "", "BOYS": "男孩款",
    "GIRLS": "女孩款", "FLORA": "花卉", "CHARLIE": "查理", "LOLA": "洛拉",
    "MARAKESH": "玛拉喀什", "STICK": "带杆",
    # 节庆 / 装饰补词
    "BAUBLE": "圣诞球", "BAUBLES": "圣诞球", "MERRY": "快乐", "NOEL": "圣诞",
    "SANTA": "圣诞老人", "SANTAS": "圣诞老人", "XMAS": "圣诞", "WREATH": "花环",
    "STOCKING": "圣诞袜", "SOCK": "袜子", "CRACKER": "拉炮", "CONE": "圆锥",
    "WISH": "许愿", "LIST": "清单", "LETTERS": "字母", "SCANDINAVIAN": "北欧风",
    "FOLKART": "民间艺术", "GIANT": "巨型", "DEC": "装饰", "DECORATIONS": "装饰",
    "PANNETONE": "意式圣诞面包", "REEL": "线轴", "CHALKBOARD": "黑板",
    # 文具手工
    "CLAY": "黏土", "MODELLING": "塑形", "KNITTING": "编织", "NOTEBOOKS": "笔记本",
    "NOTEBOOK": "笔记本", "PARCEL": "包裹", "SHOULDER": "肩", "STRIPES": "条纹",
    "STRIPEY": "条纹", "TAILS": "尾巴", "HEADS": "头", "MICE": "老鼠",
    "MOLLY": "莫莉", "NANCY": "南希", "ROSIE": "罗茜", "PRINCESS": "公主",
    "DELUXE": "豪华", "COLOURED": "彩色", "TRAVEL": "旅行", "BUTTERFLY": "蝴蝶",
    # 饰品配件
    "BROCADE": "织锦", "BROWN": "棕色", "BUBBLEGUM": "泡泡糖", "CARNIVAL": "嘉年华",
    "CHOC": "巧克力", "COIN": "硬币", "COSMETIC": "化妆", "DIAMOND": "钻石",
    "DINOSAUR": "恐龙", "DREAM": "梦幻", "FOB": "钥匙扣", "KEYFOB": "钥匙扣",
    "FOLDING": "折叠", "FRONT": "前", "BACK": "后", "GARAGE": "车库", "GUM": "口香糖",
    "KEY": "钥匙", "KEYRING": "钥匙圈", "KEYRINGS": "钥匙圈", "NAPKIN": "餐巾",
    "PIG": "小猪", "RINGS": "戒指", "SHED": "工具房", "SOUND": "发声",
    "SUNGLASSES": "太阳镜", "SWEETHEART": "心形", "TUTTI": "水果", "FRUTTI": "水果",
    "ASSTD": "混装", "BASEBALL": "棒球", "BADGES": "徽章", "BOOT": "靴子",
    "BABUSHKA": "套娃", "SO": "", "AM": "",
    # 灯具 / 卫浴 / 家纺
    "AGED": "做旧", "CACTI": "仙人掌", "CHERRY": "樱桃", "FLUTED": "凹槽",
    "GAZEBO": "凉亭", "HOMEMADE": "手工", "LILY": "百合", "LOVEBIRD": "爱情鸟",
    "MULTI": "多色", "SINGLE": "单头", "STRING": "串", "TABLE": "桌面",
    "TURQUOISE": "湖蓝", "VANILLA": "香草", "SCENTED": "香氛", "BATH": "沐浴",
    "BATHS": "浴", "BREAD": "面包", "CHEST": "箱", "CHICK": "小鸡", "COAT": "衣帽",
    "CONTAINER": "收纳盒", "CUPID": "丘比特", "FOOD": "食物", "GLOSS": "亮面",
    "HOUSE": "房子", "ICE": "冰", "KNITTED": "针织", "LIP": "唇", "PEN": "笔",
    "POLKA": "波点", "POORLY": "病号", "SCARF": "围巾", "SKULLS": "骷髅",
    "SUNDAE": "圣代", "BELLE": "贝儿", "CURTAIN": "窗帘", "DELIGHT": "悦享",
    "EMBROIDERED": "刺绣", "ENCHANTED": "魔法", "FABRIC": "布料", "FANCY": "精致",
    "FONT": "字体", "FOREST": "森林", "JARDINIERE": "花槽", "LAVENDER": "薰衣草",
    "LILAC": "淡紫", "PADDED": "绗缝", "PLACEMAT": "餐垫", "PLACEMATS": "餐垫",
    "POMPOM": "毛球", "QUILT": "被子", "QUILTED": "绗缝", "SEAT": "坐垫",
    "SWEET": "甜心", "SWISS": "瑞士", "TABLECLOTH": "桌布", "THROW": "盖毯",
    "WASH": "洗水", "CLASSIC": "经典", "CHILDRENS": "儿童", "COVER": "套",
    # 玩具 / 花园
    "BEAR": "小熊", "BINGO": "宾果", "BIRDHOUSE": "鸟屋", "BLOCKS": "积木",
    "BUILDING": "积木", "CAMOFLAGE": "迷彩", "CHILDREN": "儿童", "DOCTOR'S": "医生",
    "DOMINOES": "多米诺", "DONKEY": "小驴", "ELEPHANT": "大象", "GLOVES": "手套",
    "HORSE": "小马", "JIGSAW": "拼图", "LADDERS": "梯子", "MOUSE": "老鼠",
    "NURSE'S": "护士", "PAINTED": "彩绘", "PICTURE": "图画", "PLAYHOUSE": "游戏屋",
    "POPPY'S": "波比", "PUZZLES": "拼图", "ROCKING": "摇摇", "ROPE": "绳",
    "SEASIDE": "海滨", "SHIRT": "衬衫", "SKIPPING": "跳绳", "SKITTLES": "保龄球",
    "SNAKES": "蛇", "SOFT": "毛绒", "SOLDIER": "士兵", "SPINNING": "旋转",
    "STICKS": "棒", "TAIL": "尾巴", "TEDDY": "泰迪熊", "TIDY": "收纳",
    "TOOL": "工具", "TOPS": "上衣", "TOY": "玩具", "TOYS": "玩具", "UP": "",
    "WHEELBARROW": "手推车", "BIRDCAGE": "鸟笼", "BOTANICAL": "植物", "BRUSH": "刷子",
    "BUNNY": "兔子", "CAN": "罐", "COCKTAIL": "鸡尾酒", "COVENT": "考文特",
    "CROQUET": "槌球", "DAISY": "雏菊", "DECORATIVE": "装饰", "ENGLISH": "英式",
    "FORK": "叉", "GAOLERS": "狱卒", "GARDENING": "园艺", "GARDENS": "花园",
    "GROW": "种植", "HERB": "香草", "HERBS": "香草", "KEYS": "钥匙", "LADDER": "梯子",
    "LANDMARK": "地标", "MARKER": "标牌", "MINATURE": "迷你", "OWN": "",
    "PARASOLS": "阳伞", "PLANT": "植物", "ROUNDERS": "圆场棒球", "SECATEURS": "修枝剪",
    "SKETCHBOOK": "速写本", "THERMOMETER": "温度计", "TOOLS": "工具", "TROWEL": "小铲",
    "WALL": "壁挂", "WATERING": "浇水", "WINDMILL": "风车", "YOUR": "",
    "A": "", "FOR": "",
    # 复合词补漏
    "TREETOP": "树顶", "TREE": "圣诞树", "HEARTS": "心形", "BEDROOM": "卧室",
    "LIVINGROOM": "客厅", "BATHROOM": "浴室", "PICK": "挑棒", "CAST": "铸铁",
    "BUBBLE": "泡泡", "NIGHT": "夜间", "DOOR": "门口",
    "TOP": "顶端", "RECYCLING": "再生", "RECIPE": "食谱", "YELLOW": "黄色",
    "NESTING": "套叠", "GRAND": "大", "WORLDWAR": "二战", "GLIDERS": "滑翔机",
    "SPICE": "香料", "DESIGNS": "设计", "DESIGNER": "设计师",
    "LUNCHBOX": "午餐盒", "BISCUIT": "饼干", "JAM": "果酱",
    "MAKING": "制作", "PICNIC": "野餐",
}


def _apply_phrases(text: str) -> str:
    """把多词短语替换成占位符，避免被后续逐词翻译拆散。

    - 按长度倒序匹配，先吃更具体的短语（``FAIRY CAKE`` 不会被 ``CAKE CASES`` 抢走）；
    - 用 ``\b`` 卡词边界，避免 ``LED`` 误伤 ``RUFFLED`` 这类包含关系。
    """
    out = text
    for i, (phrase, _zh) in enumerate(_PHRASE_ORDER):
        if phrase not in out:
            continue
        out = re.sub(rf"(?<![A-Z0-9']){re.escape(phrase)}(?![A-Z0-9'])",
                     f"\x01{i}\x02", out)
    return out


def _restore_phrases(text: str) -> str:
    def repl(m: re.Match) -> str:
        idx = int(m.group(1))
        return _PHRASE_ORDER[idx][1]

    return re.sub(r"\x01(\d+)\x02", repl, text)


_NUM_WORDS = {
    "ONE": 1, "TWO": 2, "THREE": 3, "FOUR": 4, "FIVE": 5, "SIX": 6,
    "SEVEN": 7, "EIGHT": 8, "NINE": 9, "TEN": 10, "TWELVE": 12,
}


def zh_desc(desc: str) -> str:
    """把一条英文商品描述译成中文；不认识的词保留原文，不臆造。"""
    if desc is None:
        return ""
    raw = str(desc).strip()
    if not raw:
        return ""

    text = raw.upper()
    # 数量词先统一成中文习惯：SET/5 → 5 件套，PACK OF 72 → 72 只装，SET OF 4 / SET4 → 4 件套
    text = re.sub(r"SET\s*/\s*(\d+)", lambda m: f" {m.group(1)} 件套 ", text)
    text = re.sub(r"SET\s*OF\s*(\d+)", lambda m: f" {m.group(1)} 件套 ", text)
    text = re.sub(r"SET(\d+)", lambda m: f" {m.group(1)} 件套 ", text)
    text = re.sub(r"PACK\s*OF\s*(\d+)", lambda m: f" {m.group(1)} 只装 ", text)
    text = re.sub(r"(\d+)\s*(?:PC|PIECE|PIECES)\b", lambda m: f" {m.group(1)} 件 ", text)
    text = re.sub(r"(\d+)\s*TIER\b", lambda m: f" {m.group(1)} 层 ", text)
    text = re.sub(r"(\d+)'S\b", lambda m: f" {m.group(1)} 年代 ", text)

    text = _apply_phrases(text)

    pieces: list[str] = []
    for token in re.findall(r"\x01\d+\x02|[A-Z0-9']+|\d+|[^\sA-Z0-9'\x01\x02]+", text):
        if token.startswith("\x01"):
            pieces.append(token)
        elif token.isdigit():
            pieces.append(token)
        elif token in TOKENS:
            pieces.append(TOKENS[token])
        elif token in _NUM_WORDS:
            pieces.append(str(_NUM_WORDS[token]))
        else:
            pieces.append(token)

    joined = ""
    for p in pieces:
        if p == "":
            continue
        if p.isdigit() or (p and p[0].isdigit() and p[-1].isdigit() is False):
            joined += (" " if joined else "") + p
        elif joined and joined[-1].isdigit():
            joined += " " + p
        else:
            joined += p

    joined = _restore_phrases(joined)
    joined = re.sub(r"\s+", " ", joined).strip(" ,.;·")
    return joined or raw


def zh_sku(code: str, desc: str) -> str:
    """单品下钻统一入口：人工校对的优先，其次规则翻译。"""
    key = str(code).strip().upper()
    if key in NAME_ZH:
        return NAME_ZH[key]
    return zh_desc(desc)


def has_english(text: str) -> bool:
    """判断译名里是否还残留英文（用于覆盖率自检与文档说明）。

    ``LED`` 在中文语境里本来就按英文写，算作合法译名。
    """
    cleaned = re.sub(r"LED", "", str(text))
    return bool(re.search(r"[A-Z]{2,}", cleaned))


# ---------------------------------------------------------------- 商品语义词
# 商品语义模块按单词统计（w 级 token，不是整条货名），所以需要一层"单词 → 中文意思"。
# 只收词量靠前的两百来个词；没收录的词保留英文原文，跟 zh_desc 一个原则。
WORD_ZH = {
    # 颜色
    "RED": "红色", "WHITE": "白色", "PINK": "粉色", "BLUE": "蓝色", "BLACK": "黑色",
    "GREEN": "绿色", "YELLOW": "黄色", "SILVER": "银色", "GOLD": "金色", "CREAM": "米色",
    "IVORY": "象牙白", "GREY": "灰色", "ORANGE": "橙色", "PURPLE": "紫色", "BROWN": "棕色",
    "COLOUR": "彩色", "COLOURED": "彩色", "MULTI": "多色",
    # 器型 / 品类
    "BAG": "纸袋", "JUMBO": "大号", "BOX": "盒子", "HOLDER": "托架", "CAKE": "蛋糕",
    "CAKESTAND": "蛋糕架", "TIER": "层", "PAPER": "纸品", "TEA": "茶",
    "T-LIGHT": "茶蜡", "BOTTLE": "瓶", "HOT": "热", "WATER": "水",
    "GLASS": "玻璃", "MUG": "马克杯", "CUP": "杯子", "BOWL": "碗", "PLATE": "盘子",
    "CUTLERY": "餐具", "KITCHEN": "厨房", "STORAGE": "收纳", "TIN": "铁盒", "JAR": "罐",
    "BASKET": "篮子", "TRAY": "托盘", "MAT": "垫", "DOORMAT": "门垫", "DOOR": "门",
    "FRAME": "相框", "CLOCK": "时钟", "SIGN": "标牌", "CARD": "卡片", "CASE": "盒",
    "CASES": "盒", "COVER": "封套", "TOWEL": "毛巾", "APRON": "围裙", "LUNCH": "午餐",
    "PANTRY": "食品储藏", "STAND": "支架", "RACK": "架子", "HOOK": "挂钩", "HANGING": "挂饰",
    "WALL": "墙面", "DOORSTOP": "门挡", "CUSHION": "靠垫", "THROW": "盖毯",
    # 材质 / 工艺
    "METAL": "金属", "WOODEN": "木质", "WOOD": "木", "CERAMIC": "陶瓷", "PORCELAIN": "瓷",
    "WICKER": "藤编", "COTTON": "棉", "LINEN": "亚麻", "LACE": "蕾丝", "FELT": "毛毡",
    "FELTCRAFT": "毛毡手工", "CRAFT": "手工", "KIT": "套装", "CHAIN": "纸链", "PAPERCHAIN": "纸链",
    "KNITTED": "针织", "EMBROIDERED": "刺绣", "PRINTED": "印花", "PAINTED": "手绘",
    # 纹样 / 风格
    "HEART": "心形", "SPOT": "圆点", "SPOTTY": "圆点", "POLKADOT": "波点", "DOT": "圆点",
    "STRIPE": "条纹", "STRIPED": "条纹", "FLORAL": "花卉", "FLOWER": "花朵", "ROSE": "玫瑰",
    "PAISLEY": "佩斯利纹", "RETRO": "复古", "VINTAGE": "复古", "UNION": "米字旗",
    "REGENCY": "摄政纹", "DOILY": "蕾丝纸垫", "SCALLOP": "扇形边", "RUFFLED": "荷叶边",
    # 节庆 / 场景
    "CHRISTMAS": "圣诞", "XMAS": "圣诞", "ADVENT": "降临节", "PARTY": "派对",
    "BUNTING": "彩旗", "GARLAND": "花环", "DECORATION": "装饰", "ORNAMENT": "挂饰",
    "TREE": "圣诞树", "STAR": "星星", "SNOWFLAKE": "雪花", "ANGEL": "天使", "JACK": "杰克（南瓜）",
    "HALLOWEEN": "万圣节", "EASTER": "复活节", "WEDDING": "婚礼", "BABY": "婴儿",
    "BIRTHDAY": "生日", "GIFT": "礼品", "WRAP": "包装纸", "TAG": "吊牌",
    # 动物 / 卡通
    "BIRD": "小鸟", "BIRDIE": "小鸟", "OWL": "猫头鹰", "RABBIT": "兔子", "BUNNY": "兔子",
    "CAT": "猫", "DOG": "狗", "BUTTERFLY": "蝴蝶", "FISH": "鱼", "BEAR": "熊",
    "SPACEBOY": "太空男孩", "FAIRY": "仙女", "DOLL": "玩偶", "TOY": "玩具", "GAME": "游戏",
    "SKULL": "骷髅", "PIRATE": "海盗",
    # 灯具
    "LIGHT": "灯", "LIGHTS": "灯串", "LIGHTING": "灯具", "LANTERN": "灯笼", "CANDLE": "蜡烛",
    "CANDLES": "蜡烛", "NIGHTLIGHT": "小夜灯", "FAIRYLIGHTS": "仙女灯串",
    # 文具 / 纸品
    "NOTEBOOK": "笔记本", "JOURNAL": "手账本", "SKETCHBOOK": "素描本", "PEN": "笔",
    "PENCIL": "铅笔", "CHALKBOARD": "黑板", "STICKER": "贴纸", "SHEET": "纸", "ENVELOPE": "信封",
    "ART": "艺术", "DRAWING": "绘图", "COLOURING": "涂色",
    # 卫浴 / 个护
    "WASHBAG": "洗漱包", "COSMETIC": "化妆", "SOAP": "肥皂", "HAND": "手", "HANDCREAM": "护手霜",
    "BATH": "沐浴", "SPONGE": "海绵", "MIRROR": "镜子", "BRUSH": "刷子", "COMB": "梳子",
    # 其余高频
    "KEEP": "保持", "CALM": "平静", "SIGN": "标牌", "SPACE": "太空", "WORLD": "世界",
    "WOODLAND": "森林", "GARDEN": "花园", "BIRD": "小鸟", "MINI": "迷你", "SMALL": "小号",
    "LARGE": "大号", "MEDIUM": "中号", "ROUND": "圆形", "SQUARE": "方形", "OVAL": "椭圆",
    "PACK": "装", "PAIR": "对", "DOZEN": "打",
}


def zh_word(word: str) -> str:
    """商品语义模块的单个词翻译；没收录就返回原词（大写）。"""
    key = str(word).strip().upper()
    return WORD_ZH.get(key, key)


# ---------------------------------------------------------------- 语言分支入口
# 界面是双语的：中文界面用译名，切到英文时用数据里的原始英文描述，
# 这样英文页面上不会出现夹生的中文货名。
def sku_name(code: str, desc: str) -> str:
    from src import i18n

    if i18n.is_en():
        return str(desc)
    return zh_sku(code, desc)


def word_name(word: str) -> str:
    from src import i18n

    if i18n.is_en():
        return str(word).strip().lower()
    return zh_word(word)
