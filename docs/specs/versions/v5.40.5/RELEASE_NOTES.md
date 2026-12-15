# v5.40.5

**Vykonávač kontrol sa po reštarte svojho Dockera vráti do práce sám.** Vykonávač kontrol projektu na ANDROSe nemá
vlastnú sieť, používa sieť svojho Dockera. Keď sa tento Docker reštartoval, napríklad po štarte servera, vykonávač
ostal v starej sieti bez spojenia: na GitHube bol odhlásený a kontroly projektu čakali, hoci nič nehlásilo chybu. Po
štarte ANDROSu 15.12.2026 sa to stalo trom z 34 vykonávačov. Vykonávač si teraz sieť stráži sám: keď ju stratí
a jeho Docker už znova beží, ukončí sa a Docker ho naštartuje do novej siete, takže sa do pár minút prihlási na GitHub.
Bežiace vykonávače dostanú túto stráž pri prevedení na nový predpis.
