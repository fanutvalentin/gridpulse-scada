# GridPulse SCADA

Simulator si dispecerat paralel pentru monotorizarea unei retele electroenergetice

## Functionalitati 
- Monitorizare retea electrica (surse hidro, eolian, solar, termo + noduri de consum)
- Colectare concurenta a datelor de telemetrie folosind `threading` (`Thread`, `Queue`, `Lock`)
- Analiza de contingenta (N-1) si simulari Monte Carlo in paralel cu `multiprocessing`
- Interfata grafica interactiva si export rapoarte

## Rulare locala
```bash
pip install -r requirements.txt
streamlit run app.py
```