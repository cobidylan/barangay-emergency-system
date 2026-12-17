## **BARANGAY EMERGENCY INCIDENT REPORTING AND DISPATCH SYSTEM**

How to run the program

<br>

**REQUIREMENTS**

- Python 3.8 or newer. No other packages are needed (standard library only).
- No internet connection is needed.

<br>

**STEPS**

**1.** Extract the folder "database" (keep all files together).

**2.** Open a terminal inside the "database" folder.

**3.** Start the system:

**Windows:**            py app.py
       
**macOS / Linux:**     python3 app.py

**4.** Open a browser and go to:  http://localhost:8000

**5.** Use the "Acting as" box at the top right to choose who is logged in

   (Admin, Dispatcher, Responder, or Resident). Dispatching and reports follow the business rules for that role.

<br>

**OTHER COMMANDS**

- Rebuild the database from scratch:  bash build_db.sh
  
  (or press "Reset to demo data" in the Database and Tests tab)
  
- Run the 17 business-rule tests:      python3 tests.py
  
- Console walkthrough of the system:   python3 demo.py
<br>

**FILES**

- app.py             the website and its server
  
- schema.sql         13 database tables
  
- rules.sql          business-rule triggers (rules enforced by the database)
  
- seed.sql           demo data (users, incidents in every status, dispatches)
  
- barangay.db        the ready-made SQLite database
  
- tests.py / demo.py test and demo scripts
  
- build_db.sh        rebuilds barangay.db
<br>

**DATABASE ACCESS**

Open barangay.db with DB Browser for SQLite (free, sqlitebrowser.org) to view and query every table directly.

<br>

**TO STOP THE SERVER**

Press **Ctrl+C** in the terminal.
