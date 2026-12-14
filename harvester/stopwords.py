"""Palabras vacías por idioma (se comparan ya sin tildes y en minúscula).

Incluye, además de las gramaticales, rótulos periodísticos que no identifican un hecho
("directo", "última hora", "opinión", "live", "updates"…).
"""

_ES = """
a al algo algun alguna algunas alguno algunos ante antes aqui asi aun aunque bajo bien cada casi como con contra cual cuales
cuando cuanto de del desde donde dos durante e el ella ellas ello ellos en entre era eran es esa esas ese eso esos esta estaba
estan estar este esto estos fue fueron ha haber habia han hasta hay hace hacen la las le les lo los mas me mi mientras mismo muy
nada ni no nos nosotros o otra otras otro otros para pero poco por porque que quien quienes se sea segun ser si sido sin sobre
solo son su sus tambien tan tanto te tiene tienen todo todos tras tu un una uno unos unas usted ya yo puede pueden sera seran
estas este cuyo cuya donde hacia ademas dice dijo segun sus tras va van ver vez veces nuevo nueva nuevos nuevas mas menos ano anos
dia dias hoy ayer manana semana mes meses primera primero ultima ultimo ultimos ultimas hora horas directo opinion video videos
foto fotos galeria entrevista tribuna editorial columna analisis podcast newsletter claves cronica minuto asi lunes martes
miercoles jueves viernes sabado domingo enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre
quiere quieren tener hacer decir llega llegan pide piden tras sus cree creen pasa deja dejan sigue siguen parte frente
"""

_EN = """
a about after again against all also am an and any are as at be because been before being between both but by can could did do
does doing down during each few for from further had has have having he her here hers him his how i if in into is it its itself
just me more most my no nor not now of off on once only or other our out over own same she should so some such than that the
their them then there these they this those through to too under until up very was we were what when where which while who whom
why will with would you your yours new says said say live updates update latest news today week year years day days first last
video watch opinion analysis explainer podcast newsletter photos photo how what why here monday tuesday wednesday thursday friday
saturday sunday january february march april may june july august september october november december get gets got make makes
could would one two three amid over after into via per more than
"""

_FR = """
a au aux avec ce ces cette dans de des du elle elles en est et eux il ils je la le les leur leurs lui ma mais me meme mes moi mon
ne nos notre nous on ou par pas pour qu que qui sa se ses son sur ta te tes toi ton tu un une vos votre vous c d j l m n s t y
ete etre avoir fait faire plus moins tres aussi apres avant entre sans sous chez contre selon depuis encore deja ans annee jour
jours direct video opinion analyse entretien tribune lundi mardi mercredi jeudi vendredi samedi dimanche janvier fevrier mars
avril mai juin juillet aout septembre octobre novembre decembre comment pourquoi quand ce qui
"""

_DE = """
aber alle als also am an auch auf aus bei bin bis bist da damit dann das dass dein dem den der des dich die dir doch dort du durch
ein eine einem einen einer eines er es euer fur hat hatte ich ihr im in ist ja jede kann kein mich mir mit nach nicht noch nun nur
ob oder sein seine sich sie sind so uber um und uns unser von vor war waren was weil wenn wer wie wir wird wo zu zum zur heute
gestern morgen jahr jahre jahren live ticker video kommentar analyse interview montag dienstag mittwoch donnerstag freitag samstag
sonntag januar februar marz april mai juni juli august september oktober november dezember neue neuen neuer mehr gegen
"""

_IT = """
a ad al alla alle anche che chi ci con da dal dalla dei del della delle di e gli ha hanno i il in la le lo ma mi nel nella non per
piu se si sono su sul sulla tra un una uno come dopo prima oggi ieri anni anno giorno diretta video opinione analisi intervista
lunedi martedi mercoledi giovedi venerdi sabato domenica cosa perche quando nuovo nuova contro
"""

_PT = """
a ao aos as com como da das de do dos e ela ele em entre era essa esse esta este eu foi ha isso mais mas me na nas no nos o os ou
para pela pelo por que se sem ser seu sua sao tambem um uma uns umas ja apos ano anos dia hoje ontem direto video opiniao analise
entrevista segunda terca quarta quinta sexta sabado domingo novo nova contra sobre
"""

STOP = {k: set(v.split()) for k, v in {"es": _ES, "en": _EN, "fr": _FR, "de": _DE, "it": _IT, "pt": _PT}.items()}
