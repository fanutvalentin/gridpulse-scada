# GridPulse SCADA

Simulator si dispecerat paralel pentru monotorizarea unei retele electroenergetice

## Functionalitati 
- Monitorizare retea electrica (surse hidro, eolian, solar, termo + noduri de consum)
- Colectare concurenta a datelor de telemetrie folosind `threading` (`Thread`, `Queue`, `Lock`)
- Analiza de contingenta (N-1) si simulari Monte Carlo in paralel cu `multiprocessing`
- Interfata grafica interactiva si export rapoarte

## Structura proiectului
```text
gridpulse-scada/
├── .streamlit/
│   └── config.toml         
├── core/
│   ├── grid_model.py       
│   ├── telemetry.py        
│   └── contingency.py     
├── ui/
│   └── charts.py          
├── tests/
│   └── test_grid.py        
├── app.py                  
└── requirements.txt
```

## Instalare și rulare locală
```bash
git clone [https://github.com/fanutvalentin/gridpulse-scada.git](https://github.com/fanutvalentin/gridpulse-scada.git)
cd gridpulse-scada
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

## Rulare teste unitare
```bash
python -m unittest discover -s tests -v
```