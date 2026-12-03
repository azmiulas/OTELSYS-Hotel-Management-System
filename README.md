# OTELSYS - Hotel Management System

OTELSYS is an end-to-end desktop Property Management System (PMS) engineered specifically for front-office operations, guest profile management, automated night auditing, and multi-currency financial tracking in the hospitality industry.

## Features

- **Relational Database Architecture**: Built on SQLite with normalized tables for guests (`Misafirler`), multi-guest tracking, dynamic status mapping, ledger accounts (`payment`), and departmental expenses (`posting`).
- **Interactive Room Management**: Real-time room status monitoring supporting cleaning states (Clean, Dirty, Out-of-Order, Blocked) with contextual operational controls.
- **Financial Control**: Multi-currency handling (TL, EUR, USD, GBP) for automated guest ledger balancing and night audit reporting.
- **Regulatory Compliance**: Dynamic field validation ensuring accurate guest data collection and statutory reporting integration.

## Architecture

- **Language**: Python
- **GUI Framework**: Tkinter
- **Database**: SQLite3
- **Data Validation**: `pycountry` for nationality verification, `tkcalendar` for date handling.

## Installation

1. Clone the repository:
   ```bash
   git clone https://github.com/azmiulas/OTELSYS-Hotel-Management-System.git
   ```
2. Navigate to the project directory:
   ```bash
   cd OTELSYS-Hotel-Management-System
   ```
3. Run the application:
   ```bash
   python otelsys.py
   ```

## Database Schema Overview

The system relies on primary and foreign key constraints to maintain data integrity across reservations, guest profiles, and financial ledgers. Relational joins (`JOIN`) ensure seamless data retrieval during shift handovers and night audits.
