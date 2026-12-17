#!/bin/sh
# Rebuild barangay.db from scratch: schema -> rules -> seed
set -e
rm -f barangay.db
sqlite3 barangay.db < schema.sql
sqlite3 barangay.db < rules.sql
sqlite3 barangay.db < seed.sql
echo "barangay.db rebuilt"
