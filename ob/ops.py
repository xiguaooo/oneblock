"""Single schema: Scratch opcode, DSL spelling, ordered slots. @=field, :=input override."""
from dataclasses import dataclass

@dataclass(frozen=True)
class Spec:
    name: str
    kind: str
    args: tuple
    slots: tuple

OPS, NAMES = {}, {}

def group(cat, kind, lines):
    for line in lines.strip().splitlines():
        key, name, *params = line.split()
        op = cat+'_'+key
        full = ('event' if kind=='hat' else cat)+'.'+name
        names, slots = [], []
        for p in params:
            n,_,slot=p.partition(':'); names.append(n); slots.append(slot or n.upper())
        OPS[op]=Spec(full,kind,tuple(names),tuple(slots)); NAMES[full]=op

group('motion','cmd','''
movesteps move_steps steps
turnright turn_right deg:DEGREES
turnleft turn_left deg:DEGREES
goto go_to target:TO
gotoxy go_to_xy x y
glideto glide_to secs target:TO
glidesecstoxy glide_to_xy secs x y
pointindirection point_in_direction deg:DIRECTION
pointtowards point_towards target:TOWARDS
changexby change_x_by dx
setx set_x x
changeyby change_y_by dy
sety set_y y
ifonedgebounce if_on_edge_bounce
setrotationstyle set_rotation_style style:@STYLE
''')
group('motion','expr','''
xposition x_position
yposition y_position
direction direction''')
group('looks','cmd','''
sayforsecs say_for_secs msg:MESSAGE secs
say say msg:MESSAGE
thinkforsecs think_for_secs msg:MESSAGE secs
think think msg:MESSAGE
switchcostumeto switch_costume name:COSTUME
nextcostume next_costume
switchbackdropto switch_backdrop name:BACKDROP
switchbackdroptoandwait switch_backdrop_and_wait name:BACKDROP
nextbackdrop next_backdrop
changesizeby change_size_by delta:CHANGE
setsizeto set_size pct:SIZE
changeeffectby change_effect_by effect:@EFFECT val:CHANGE
seteffectto set_effect effect:@EFFECT val:VALUE
cleargraphiceffects clear_graphic_effects
show show
hide hide
gotofrontback go_to_layer layer:@FRONT_BACK
goforwardbackwardlayers shift_layers dir:@FORWARD_BACKWARD n:NUM''')
group('looks','expr','''
costumenumbername costume_info kind:@NUMBER_NAME
backdropnumbername backdrop_info kind:@NUMBER_NAME
size size''')
group('sound','cmd','''
playuntildone play_sound_until_done name:SOUND_MENU
play start_sound name:SOUND_MENU
stopallsounds stop_all_sounds
changeeffectby change_sound_effect_by effect:@EFFECT val:VALUE
seteffectto set_sound_effect effect:@EFFECT val:VALUE
cleareffects clear_sound_effects
changevolumeby change_volume_by delta:VOLUME
setvolumeto set_volume pct:VOLUME''')
group('sound','expr','volume volume')
group('event','hat','''
whenflagclicked when_green_flag
whenkeypressed when_key_pressed key:@KEY_OPTION
whenthisspriteclicked when_clicked
whenstageclicked when_stage_clicked
whenbackdropswitchesto when_backdrop_switches name:@BACKDROP
whengreaterthan when_greater_than metric:@WHENGREATERTHANMENU val:VALUE
whenbroadcastreceived when_broadcast_received msg:@BROADCAST_OPTION''')
group('event','cmd','''
broadcast broadcast msg:BROADCAST_INPUT
broadcastandwait broadcast_and_wait msg:BROADCAST_INPUT''')
group('control','hat','start_as_clone when_clone_start')
group('control','block','''
repeat repeat n:TIMES
forever forever
if if cond:CONDITION
if_else if_else cond:CONDITION
repeat_until repeat_until cond:CONDITION''')
group('control','cmd','''
wait wait secs:DURATION
wait_until wait_until cond:CONDITION
stop stop option:@STOP_OPTION
create_clone_of create_clone target:CLONE_OPTION
delete_this_clone delete_this_clone''')
group('sensing','cmd','''
askandwait ask_and_wait prompt:QUESTION
setdragmode set_drag_mode mode:@DRAG_MODE
resettimer reset_timer''')
group('sensing','expr','''
touchingobject touching target:TOUCHINGOBJECTMENU
touchingcolor touching_color hex:COLOR
coloristouchingcolor color_touching_color c1:COLOR c2:COLOR2
distanceto distance_to target:DISTANCETOMENU
answer answer
keypressed key_pressed key:KEY_OPTION
mousedown mouse_down
mousex mouse_x
mousey mouse_y
loudness loudness
timer timer
of property_of target:OBJECT prop:@PROPERTY
current current_time unit:@CURRENTMENU
dayssince2000 days_since_2000
username username''')
group('operator','expr','''
add add num1 num2
subtract subtract num1 num2
multiply multiply num1 num2
divide divide num1 num2
random pick_random a:FROM b:TO
gt gt a:OPERAND1 b:OPERAND2
lt lt a:OPERAND1 b:OPERAND2
equals equals a:OPERAND1 b:OPERAND2
and and a:OPERAND1 b:OPERAND2
or or a:OPERAND1 b:OPERAND2
not not a:OPERAND
join join s1:STRING1 s2:STRING2
letter_of letter_of i:LETTER s:STRING
length length_of s:STRING
contains contains s1:STRING1 s2:STRING2
mod mod num1 num2
round round_num n:NUM
mathop math_op op:@OPERATOR n:NUM''')
group('data','expr','''
variable variable variable:@VARIABLE
listcontents list_contents list:@LIST
itemoflist list_item list:@LIST idx:INDEX
itemnumoflist list_index_of list:@LIST item
lengthoflist list_length list:@LIST
listcontainsitem list_contains list:@LIST item''')
group('data','cmd','''
setvariableto set_variable variable:@VARIABLE value
changevariableby change_variable_by variable:@VARIABLE value
showvariable show_variable variable:@VARIABLE
hidevariable hide_variable variable:@VARIABLE
addtolist list_add list:@LIST item
deleteoflist list_delete list:@LIST idx:INDEX
deletealloflist list_clear list:@LIST
insertatlist list_insert list:@LIST idx:INDEX item
replaceitemoflist list_replace list:@LIST idx:INDEX item
showlist show_list list:@LIST
hidelist hide_list list:@LIST''')
group('pen','cmd','''
clear clear
stamp stamp
penDown pen_down
penUp pen_up
setPenColorToColor set_color color
changePenColorParamBy change_color_param_by param:COLOR_PARAM value
setPenColorParamTo set_color_param param:COLOR_PARAM value
changePenSizeBy change_size_by size
setPenSizeTo set_size size
setPenHueToNumber set_hue hue
changePenHueBy change_hue_by hue
setPenShadeToNumber set_shade shade
changePenShadeBy change_shade_by shade''')
group('music','cmd','''
playDrumForBeats play_drum drum beats
restForBeats rest beats
playNoteForBeats play_note note beats
setInstrument set_instrument instrument
setTempo set_tempo tempo
changeTempo change_tempo_by tempo''')
group('music','expr','getTempo tempo')
CORE={'motion','looks','sound','event','control','sensing','operator','data','procedures','argument'}
EXT={'music','pen','videoSensing','text2speech','translate','makeymakey','microbit','ev3','boost','wedo2','gdxfor'}
for key in OPS: NAMES.setdefault(key.replace('_','.',1),key)
for alias,op in {'motion.change_y':'motion_changeyby','motion.change_x':'motion_changexby','data.set_var':'data_setvariableto','data.change_var':'data_changevariableby','data.change_variable':'data_changevariableby','looks.switch_backdrop_to':'looks_switchbackdropto','sensing.touching_object':'sensing_touchingobject','control.create_clone_of':'control_create_clone_of','event.when_start_as_clone':'control_start_as_clone','pen.down':'pen_penDown','pen.up':'pen_penUp'}.items(): NAMES[alias]=op
