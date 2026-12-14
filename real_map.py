# name -> ('p',program[,fixed_note]) | ('k',kit,{kind:note}) | None (keep my synth)
P_={'Piano':0,'Flute':73,'Oboe':68,'Clarinet':71,'Bassoon':70,'Bansuri':73,'French Horn':60,'Trumpet':56,'Trombone':57,'Timpani':47,'Celesta':8,'Harp':46,
'Sitar':104,'Acoustic Guitar':25,'Choir (Aah)':52,'Violins I':48,'Violins II':49,'Violas':41,'Cellos':42,'Double Basses':43,'Piccolo':72,'English Horn':69,
'Bass Clarinet':71,'Contrabassoon':70,'Alto Flute':73,'Alto Saxophone':65,'Trumpet II':56,'French Horn II':60,'Tuba':58,'Bass Trombone':57,'Solo Violin':40,
'Violins III':48,'Pizzicato Strings':45,'Solo Cello':42,'Pizzicato Basses':45,'Marimba':12,'Vibraphone':11,'Glockenspiel':9,'Tubular Bells':14,'Shehnai':111,
'Santoor':15,'Sarangi':110,'Harmonium':20,'Soprano Saxophone':64,'Tenor Saxophone':66,'Baritone Saxophone':67,'Bass Flute':73,'Recorder':74,'Pan Flute':75,
'Tin Whistle':78,'Harmonica':22,'Duduk':69,'Flugelhorn':56,'Euphonium':58,'Cornet':56,'Muted Trumpet':59,'Trombone II':57,'Violas II':41,'Cellos II':42,
'Tremolo Strings':44,'Erhu':110,'Fiddle':110,'Mandolin':25,'Ukulele':24,'Nylon Guitar':24,'Electric Guitar Clean':27,'Electric Bass':33,'Oud':24,'Sarod':104,
'Veena':104,'Koto':107,'Harp II':46,'Electric Piano':4,'Pipe Organ':19,'Accordion':21,'Harpsichord':6,'Music Box':10,'Synth Pad':89,'Synth Arpeggio':81,
'Male Choir (Ooh)':53,'Female Choir (Ooh)':53,'Solo Soprano':54,'Solo Tenor':54,'Humming Voices':53,'Xylophone':13,'Kalimba':108,'Steel Drum':114,'Handbells':112,
'Shakuhachi':77,'Ney':77,'Bass Oboe':69,'Eb Clarinet':71,'Alto Clarinet':71,'Piccolo Trumpet':56,'Wagner Tuba':60,'Sousaphone':58,'Solo Viola':41,
'Pizzicato Violins':45,'Pizzicato Cellos':45,'Viola da Gamba':42,'Banjo':105,'Bouzouki':25,'Charango':24,'Rubab':104,'Pipa':107,'Shamisen':106,'Clavinet':7,
'Toy Piano':8,'Honky-Tonk Piano':3,'Reed Organ':20,'Boys Choir':52,'Solo Alto':54,'Solo Bass Voice':54,'Crotales':9,'Wind Chimes':112,
'Violins I B (Divisi)':48,'Violins II B (Divisi)':49,'Violas B':41,'Cellos B':42,'Basses B (Low Octave)':43,'Violins Tremolo High':44,'Violas Tremolo':44,
'Violins Sul Ponticello':49,'Violins Harmonics':40,'Violas Col Legno':45,'Cellos Col Legno':45,'Solo Double Bass':43,'Flute II':73,'Oboe II':68,'Clarinet II':71,
'Bassoon II':70,'Solo Oboe':68,'Solo Clarinet (Chalumeau)':71,'Solo Bassoon':70,'Heckelphone':69,'Basset Horn':71,'Horn III':60,'Horn IV':60,'Solo Horn':60,
'Trumpet III':56,'Solo Trumpet':56,'Trombone III':57,'Tuba II (Contrabass)':58,'Mellophone':60,'Alto Horn':60,'Timpani II':47,'Marimba II (Low)':12,'Mark Tree':9,
'Piano II (Low Octave)':0,'Piano III (High Octave)':0,'Harp III (Bass Harp)':46,'Dulcimer':15,'Cimbalom':15,'Lute':24,'Nylon Guitar II':24,'Sitar (Jhala)':104,
'Sopranos (Aah)':52,'Altos (Aah)':52,'Tenors (Aah)':52,'Basses (Aah)':52,'Boy Soprano Solo':54,'Solo Mezzo-Soprano':54,'Solo Baritone':54,'Vocalise Choir':52,
"Children's Choir":52,'Monks (Chant Drone)':53,'Synth Strings':50,'Synth Brass':62,'Bass Synth (Sub)':38,'Ambient Pad (Shimmer)':88,'Glass Harmonica':98,'Hang Drum':114}
FIXED={'Taiko':(116,43),'Ocean Drum':(122,60)}               # kind-based events on one pitch
KIT={'Triangle':(0,{'hit':81}),'Tambourine':(0,{'hit':54}),'Bass Drum':(48,{'hit':36}),'Brush Snare':(40,{'x':38}),'Hi-Hat':(0,{'c':42,'o':46}),
'Congas':(0,{'open':63,'slap':62,'tap':62}),'Bongos':(0,{'tap':60}),'Shaker':(0,{'s':82}),'Wood Block':(0,{'b':76}),'Ride Cymbal':(0,{'x':51}),
'Floor Tom':(0,{'x':41}),'Claves':(0,{'x':75}),'Castanets':(0,{'x':85}),'Snare Drum':(48,{'x':38}),'Piatti (Crash Cymbals)':(48,{'x':49}),
'Sleigh Bells':(0,{'x':83}),'Cabasa':(0,{'x':69}),'Guiro':(0,{'x':73})}
TEMPLE={'lo':60,'mid':64,'hi':67}      # program 115 (wood block) pitched
# kept as my own synthesis (no good General-MIDI equivalent): Tabla Dholak Manjira Tanpura Cajon Djembe Gong Tam-Tam Mridangam Ghatam Dhol Singing Bowl Theremin Ondes Martenot
