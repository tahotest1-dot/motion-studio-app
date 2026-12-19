# -*- coding: utf-8 -*-
"""Motion Studio নিজের data: ৭২ style, voice, music, cartoon character/background।
সব নিজের design/নাম, ওদের template/asset কপি নয়।"""
import colorsys

_CATS = [
 ("Tech/AI", ["Neon Circuit","Clean SaaS","Dark Code","Gradient Wave","Glass Panel","Pixel Retro Tech","Minimal Mono","Cyber Grid","Soft Pastel Tech"]),
 ("Promo", ["Big Sale Burst","Eid Festive","Kinetic Promo","Price Tag Pop","Countdown Urgency","Luxury Gold","Fresh Market","Flash Deal","Ribbon Banner"]),
 ("News", ["Breaking Bar","Studio Desk","Headline Bold","Map Report","Data Chart News","Live Tag","Newspaper Print","Alert Red","Calm Update"]),
 ("Education", ["Chalkboard","Notebook Paper","Whiteboard Marker","Step Ladder","Quiz Card","Formula Focus","Kids Learning","Exam Prep","Language Class"]),
 ("Cartoon", ["Storybook Soft","Village Day","City Night","Jungle Adventure","Space Trip","Underwater","Fairy Tale","Comic Panel","Puppet Stage"]),
 ("Documentary", ["Cinematic Dark","Vintage Film","Timeline History","Portrait Focus","Nature Calm","City Documentary","Science Lab","Money Chart","World Map Story"]),
 ("Social", ["Bold Caption","Meme Pop","List Top Five","Before After","Reaction Frame","Quote Card","Poll Question","Fast Facts","Hook Shock"]),
 ("Business", ["Corporate Blue","Keynote Stage","Startup Pitch","Real Estate","Restaurant Menu","Fashion Look","Fitness Energy","Travel Postcard","Wedding Elegant"]),
]
_FONTS = ["Hind Siliguri","Noto Sans Bengali","Baloo Da 2","Tiro Bangla"]
_ANIMS = ["pop","slide","fade","type"]
_TRANS = ["fade","slide-left","zoom","wipe"]
_MUSIC_BY_CAT = {"Tech/AI":"Startup Pop","Promo":"Energetic Promo","News":"News Pulse",
 "Education":"Calm Ambient","Cartoon":"Cartoon Bounce","Documentary":"Documentary Strings",
 "Social":"Festive Beat","Business":"Corporate Light"}

def _hex(h,s,l):
    r,g,b = colorsys.hls_to_rgb(h%1.0,l,s)
    return "#%02x%02x%02x" % (round(r*255),round(g*255),round(b*255))

def _slug(name):
    return name.lower().replace(" ","-").replace("/","-")

def build_styles():
    styles=[]; i=0
    for ci,(cat,names) in enumerate(_CATS):
        for ni,name in enumerate(names):
            dark = (i % 3 != 1)
            hue = (ci*0.11 + ni*0.037 + i*0.618) % 1.0
            if dark:
                bg,bg2,text = _hex(hue,.55,.10),_hex(hue+.04,.6,.20),"#ffffff"
            else:
                bg,bg2,text = _hex(hue,.65,.93),_hex(hue+.04,.7,.82),_hex(hue,.55,.16)
            styles.append({
                "id":_slug(name),"name":name,"category":cat,
                "bg":bg,"bg2":bg2,"text":text,"accent":_hex(hue+.5,.95,.55),
                "font":_FONTS[i%len(_FONTS)],"anim":_ANIMS[i%len(_ANIMS)],
                "transition":_TRANS[(i//2)%len(_TRANS)],
                "music_suggestion":_MUSIC_BY_CAT[cat],
                "preview_text":"বিশ্বস্ত ক্ষমতা, স্বপ্নের ভিডিও",
            }); i+=1
    # প্রথম ১২টা আগের পরিচিত ক্রমে সামনে রাখা (প্রতি category থেকে অন্তত ১টা)
    first=["neon-circuit","clean-saas","big-sale-burst","eid-festive","breaking-bar",
           "calm-update","chalkboard","kids-learning","storybook-soft","village-day",
           "cinematic-dark","bold-caption"]
    by={s["id"]:s for s in styles}
    return [by[x] for x in first]+[s for s in styles if s["id"] not in first]

STYLES = build_styles()
STYLE_BY_ID = {s["id"]: s for s in STYLES}

def style_by_id(style_id):
    """72 style-এর একটা id দিয়ে; custom style এখানে নেই (সেটা store-এ,
    server project["custom_style"] হিসেবে render-এ পাঠাবে)। Render-এ
    style-এর আসল প্রভাব motion_design.style_to_template দিয়ে আসে:
    palette/pattern/layout_bias/anim/transition সত্যিই বদলায়; font নাম
    bundle-এ নেই বলে font_applied=False (শুধু title মাপের ঝোঁক)।"""
    return STYLE_BY_ID.get(str(style_id or ""))

VOICE_PROFILES = [
 {"id":"bn-friendly","name":"বাংলা বন্ধুসুলভ (Gemini/Google free)","route":"gemini-tts-or-google-free","pitch":1.0,"rate":1.0,"gender":"neutral"},
 {"id":"bn-news","name":"বাংলা সংবাদ ধাঁচ","route":"gemini-tts-or-google-free","pitch":0.92,"rate":0.95,"gender":"male"},
 {"id":"bn-female","name":"বাংলা মহিলা কণ্ঠ","route":"gemini-tts-or-google-free","pitch":1.18,"rate":1.0,"gender":"female"},
 {"id":"bn-clone","name":"আমার clone voice","route":"clone-hook","pitch":1.0,"rate":1.0,"gender":"owner",
  "note":"এক বড় ২-৩ মিনিটের sample থেকে ৮টা emotion reference; clone engine যুক্ত থাকলে hook+CTA-তে clone আগে, না থাকলে সৎভাবে directed Gemini/Google fallback"},
 {"id":"char-1","name":"কার্টুন চরিত্র ১","route":"tts-pitch-shift","pitch":1.25,"rate":1.05,"gender":"character"},
 {"id":"char-2","name":"কার্টুন চরিত্র ২","route":"tts-pitch-shift","pitch":0.8,"rate":0.95,"gender":"character"},
]
VOICES = [v["name"] for v in VOICE_PROFILES]
CLONE_SLOTS = ["উৎসাহী hook","বন্ধুসুলভ স্বাভাবিক","অবাক/প্রশ্ন","সিরিয়াস সতর্ক","হাসিখুশি CTA","ডকুমেন্টারি গভীর","পডকাস্ট আড্ডা","গল্প/সংবাদ উপস্থাপক"]  # voice_direction.SAMPLE_SECTIONS-এর সাথে মিলিয়ে
EMOTION_TONE = {"উৎসাহী":{"rate":1.08,"pitch":1.06},"বন্ধুসুলভ":{"rate":1.0,"pitch":1.0},
 "অবাক":{"rate":0.96,"pitch":1.14},"সিরিয়াস":{"rate":0.92,"pitch":0.9},"হাসিখুশি CTA":{"rate":1.05,"pitch":1.1}}

# নিজের synth music — license ঝামেলা নেই, প্রতিটা track code দিয়ে তৈরি
MUSIC_TRACKS = [
 {"id":"energetic-promo","name":"Energetic Promo","mood":"promo","bpm":128,"root":261.63,"scale":[0,4,7,12],"license":"নিজের তৈরি (synth), copyright-free","source":"motion-studio-app/audio_engine.py"},
 {"id":"startup-pop","name":"Startup Pop","mood":"tech","bpm":112,"root":293.66,"scale":[0,4,7,11],"license":"নিজের তৈরি (synth), copyright-free","source":"motion-studio-app/audio_engine.py"},
 {"id":"calm-ambient","name":"Calm Ambient","mood":"calm","bpm":72,"root":220.0,"scale":[0,3,7,10],"license":"নিজের তৈরি (synth), copyright-free","source":"motion-studio-app/audio_engine.py"},
 {"id":"festive-beat","name":"Festive Beat","mood":"festive","bpm":120,"root":329.63,"scale":[0,4,7,9],"license":"নিজের তৈরি (synth), copyright-free","source":"motion-studio-app/audio_engine.py"},
 {"id":"news-pulse","name":"News Pulse","mood":"news","bpm":100,"root":196.0,"scale":[0,3,7,12],"license":"নিজের তৈরি (synth), copyright-free","source":"motion-studio-app/audio_engine.py"},
 {"id":"cartoon-bounce","name":"Cartoon Bounce","mood":"cartoon","bpm":116,"root":349.23,"scale":[0,4,9,12],"license":"নিজের তৈরি (synth), copyright-free","source":"motion-studio-app/audio_engine.py"},
 {"id":"documentary-strings","name":"Documentary Strings","mood":"documentary","bpm":80,"root":174.61,"scale":[0,3,7,10],"license":"নিজের তৈরি (synth), copyright-free","source":"motion-studio-app/audio_engine.py"},
 {"id":"corporate-light","name":"Corporate Light","mood":"business","bpm":96,"root":246.94,"scale":[0,4,7,11],"license":"নিজের তৈরি (synth), copyright-free","source":"motion-studio-app/audio_engine.py"},
 {"id":"none","name":"কোনো music নয়","mood":"none","bpm":0,"root":0,"scale":[],"license":"—","source":"—"},
]
MUSICS = [m["name"] for m in MUSIC_TRACKS]

CHARACTERS = [
 {"id":"jubok","name":"যুবক","skin":"#f2c79b","hair":"#26221f","cloth":"#2470ff","voice":"char-1","poses":["সাধারণ","হাত তোলা","ইশারা","চিন্তা"]},
 {"id":"juboti","name":"যুবতী","skin":"#f6cfa8","hair":"#3a2418","cloth":"#e0457b","voice":"bn-female","poses":["সাধারণ","হাত তোলা","ইশারা","চিন্তা"]},
 {"id":"buro","name":"বুড়ো মানুষ","skin":"#e8b98a","hair":"#e8e8e8","cloth":"#7a5c3e","voice":"char-2","poses":["সাধারণ","ইশারা","চিন্তা"]},
 {"id":"shishu","name":"শিশু","skin":"#f8d7b0","hair":"#1c1c1c","cloth":"#ffb300","voice":"char-1","poses":["সাধারণ","হাত তোলা","ইশারা"]},
 {"id":"dokandar","name":"দোকানদার","skin":"#d99e6a","hair":"#26221f","cloth":"#0a8a5f","voice":"char-2","poses":["সাধারণ","হাত তোলা","ইশারা"]},
 {"id":"shikkhok","name":"শিক্ষক","skin":"#f0c49c","hair":"#444444","cloth":"#5b3ea8","voice":"bn-news","poses":["সাধারণ","ইশারা","চিন্তা"]},
]
MOUTH_STATES = ["বন্ধ","অল্প খোলা","পুরো খোলা","হাসি","অবাক"]
BACKGROUNDS = [
 {"id":"gram","name":"গ্রাম","sky":"#bfe8ff","far":"#8fd694","near":"#4e9b47","source":"নিজের আঁকা (code)"},
 {"id":"shohor","name":"শহর","sky":"#cfd8ff","far":"#8a93b8","near":"#4a5170","source":"নিজের আঁকা (code)"},
 {"id":"ghor","name":"ঘরের ভিতর","sky":"#f7e3c3","far":"#e0b98a","near":"#a9744f","source":"নিজের আঁকা (code)"},
 {"id":"dokan","name":"দোকান","sky":"#ffe9c9","far":"#f2b26b","near":"#b96a2c","source":"নিজের আঁকা (code)"},
 {"id":"school","name":"স্কুল","sky":"#d8f3dc","far":"#95d5b2","near":"#40916c","source":"নিজের আঁকা (code)"},
 {"id":"office","name":"অফিস","sky":"#e3ecff","far":"#a9c2e8","near":"#5b7fb8","source":"নিজের আঁকা (code)"},
 {"id":"jongol","name":"জঙ্গল","sky":"#c8f0d0","far":"#5da864","near":"#2d6a35","source":"নিজের আঁকা (code)"},
 {"id":"raat","name":"রাতের আকাশ","sky":"#141a38","far":"#2a3263","near":"#171d42","source":"নিজের আঁকা (code)"},
]

def character_svg(ch, mouth="বন্ধ", pose="সাধারণ", blink=False, cloth=None):
    """স্তরে স্তরে নিজের আঁকা SVG character (শরীর/মাথা/চোখ/মুখ আলাদা)।"""
    mouth_h = {"বন্ধ":3,"অল্প খোলা":10,"পুরো খোলা":22,"হাসি":12,"অবাক":16}.get(mouth,3)
    eye_h = 2 if blink else 9
    arm = {"সাধারণ":(30,215,55,275),"হাত তোলা":(35,205,5,130),
           "ইশারা":(35,210,95,180),"চিন্তা":(35,215,80,150)}.get(pose,(30,215,55,275))
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 320">
<ellipse cx="100" cy="305" rx="58" ry="10" fill="rgba(0,0,0,.18)"/>
<rect x="62" y="185" width="76" height="105" rx="26" fill="{cloth or ch['cloth']}"/>
<line x1="{arm[0]+32}" y1="{arm[1]}" x2="{arm[2]+32}" y2="{arm[3]}" stroke="{ch['skin']}" stroke-width="17" stroke-linecap="round"/>
<line x1="132" y1="215" x2="158" y2="272" stroke="{ch['skin']}" stroke-width="17" stroke-linecap="round"/>
<circle cx="100" cy="118" r="62" fill="{ch['skin']}"/>
<path d="M38 112 a62 62 0 0 1 124 0 l0 -14 a62 48 0 0 0 -124 0 z" fill="{ch['hair']}"/>
<ellipse cx="78" cy="122" rx="7" ry="{eye_h}" fill="#222"/><ellipse cx="122" cy="122" rx="7" ry="{eye_h}" fill="#222"/>
<ellipse cx="100" cy="152" rx="15" ry="{mouth_h}" fill="#7a3324"/>
</svg>'''
