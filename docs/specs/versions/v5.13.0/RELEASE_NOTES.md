# v5.13.0

**Tikety postavenej verzie sa samy presunú do In Review.** Doteraz stáli tikety verzie v Plane v stĺpci In Progress
od zaradenia až po nasadenie do PROD, aj keď bola verzia dávno postavená a čakala na skúšku v UAT. Keď stavba
dosiahne Hotovo, NEX Studio Visual ich do minúty presunie do In Review s vetou, že verzia je postavená a overená a čaká
na skúšku v UAT a nasadenie do PROD. Stavba na Plane nečaká: keď Plane práve neodpovedá, presun sa skúsi znova o
minútu. Tiket, ktorý je medzitým zavretý, ostane, kde je.
