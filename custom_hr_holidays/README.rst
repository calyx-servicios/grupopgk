==================
Custom Hr Holidays
==================

.. !!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!
   !! This module customizes the vacation request    !!
   !!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!


.. User https://shields.io for badge creation.
.. |badge1| image:: https://img.shields.io/badge/maturity-Stable-brightgreen
    :target: https://odoo-community.org/page/development-status
    :alt: Stable
.. |badge2| image:: https://img.shields.io/badge/licence-AGPL--3-blue.png
    :target: http://www.gnu.org/licenses/agpl-3.0-standalone.html
    :alt: License: AGPL-3
.. |badge3| image:: https://img.shields.io/badge/github-calyx--servicios%2Fgrupopgk-lightgray.png?logo=github
    :target: https://github.com/calyx-servicios/grupopgk
    :alt: calyx-servicios/grupopgk.git

|badge1| |badge2| |badge3|


This module customizes the vacation request

Vacation start date and holidays
================================

For vacation leave types with a configured start weekday:

* A vacation cannot start on a holiday. Holidays are taken from Time Off >
  Public Holidays and from the Timesheets holidays calendar, for the employee
  company and working calendar.
* When the configured weekday falls on one or more consecutive holidays, the
  vacation may start on the next working day.
* The holiday rule applies to every user, on create, when dates change and on
  approval. Time Off managers remain exempt from the other vacation rules.

Install
=======

* Go to applications

* Find module "custom_hr_holidays" > Press Install


Authors
~~~~~~~

* Calyx Servicios S.A.

Contributors
~~~~~~~~~~~~

* `Calyx Servicios S.A. <https://odoo.calyx-cloud.com.ar/>`_
  
  * Ferrari, Leandro

Maintainers
~~~~~~~~~~~

This module is maintained by the Calyx Servicios S.A.

.. image:: https://ss-static-01.esmsv.com/id/13290/galeriaimagenes/obtenerimagen/?width=120&height=40&id=sitio_logo&ultimaModificacion=2020-05-25+21%3A45%3A05
   :alt: Calyx Servicios S.A.
   :target: https://odoo.calyx-cloud.com.ar/

CALYX SERVICIOS S.A. is part of the PGK Consultores economic group, member of an important global network, a world organization.
The PGK Consultores group is one of the 20 largest consultant-studios in Argentina with nearly 300 professionals.

This module is part of the `Grupo PGK <https://github.com/calyx-servicios/grupopgk.git>`_ project on GitHub.