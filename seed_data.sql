-- ==========================================================
-- USERS
-- ==========================================================
INSERT INTO USERS (FST_NAME, LAST_NAME, LOGIN, CREATED, LAST_UPD, CREATED_BY, LAST_UPD_BY)
VALUES ('Wissam', 'Azma', 'WAZMA', NOW(), NOW(), NULL, NULL);

-- ==========================================================
-- FAMILIES
-- ==========================================================
INSERT INTO FAMILIES (FAMILY_NAME, URL, CREATED, LAST_UPD, CREATED_BY, LAST_UPD_BY)
VALUES ('العظمة', NULL, NOW(), NOW(), 1, 1);

-- ==========================================================
-- PERSONS (سلسلة الآباء والأبناء)
-- ==========================================================
DO $$
DECLARE
 person_hassan INTEGER;
 person_mohammad_bk INTEGER;
 person_mousa INTEGER;
 person_hussein INTEGER;
 person_hamdan INTEGER;
 person_mohammad2 INTEGER;
 person_ismail_pasha INTEGER;
 person_ibrahim INTEGER;
 person_khalil INTEGER;
 person_ismail2 INTEGER;
 person_mohammad3 INTEGER;
 person_amin INTEGER;
 person_mahmoud INTEGER;
 person_sobhi INTEGER;
 person_wasil INTEGER;
 person_wissam INTEGER;
BEGIN
-- 1) حسن (الجد الأول)
INSERT INTO PERSONS (FST_NAME, FAMILY_ID, SEX, BIRTH_YEAR, DEATH_YEAR, NOTE,
                     FATHER_ID, MOTHER_ID, GENERATION,
                     CREATED, LAST_UPD, CREATED_BY, LAST_UPD_BY)
VALUES ('حسن', 2, 'M', NULL, NULL, NULL,
        NULL, NULL, 1,
        NOW(), NOW(), 1, 1)
RETURNING ROW_ID INTO person_hassan;

-- 2) محمد بك الكبير (ابن حسن)
INSERT INTO PERSONS (FST_NAME, FAMILY_ID, SEX, FATHER_ID, GENERATION,
                     CREATED, LAST_UPD, CREATED_BY, LAST_UPD_BY)
VALUES ('محمد بك الكبير', 2, 'M', person_hassan, 2,
        NOW(), NOW(), 1, 1)
RETURNING ROW_ID INTO person_mohammad_bk;

-- 3) موسى (ابن محمد بك الكبير)
INSERT INTO PERSONS (FST_NAME, FAMILY_ID, SEX, FATHER_ID, GENERATION,
                     CREATED, LAST_UPD, CREATED_BY, LAST_UPD_BY)
VALUES ('موسى', 2, 'M', person_mohammad_bk, 3,
        NOW(), NOW(), 1, 1)
RETURNING ROW_ID INTO person_mousa;

-- 4) حسين (ابن موسى)
INSERT INTO PERSONS (FST_NAME, FAMILY_ID, SEX, FATHER_ID, GENERATION,
                     CREATED, LAST_UPD, CREATED_BY, LAST_UPD_BY)
VALUES ('حسين', 2, 'M', person_mousa, 4,
        NOW(), NOW(), 1, 1)
RETURNING ROW_ID INTO person_hussein;

-- 5) حمدان (ابن حسين)
INSERT INTO PERSONS (FST_NAME, FAMILY_ID, SEX, FATHER_ID, GENERATION,
                     CREATED, LAST_UPD, CREATED_BY, LAST_UPD_BY)
VALUES ('حمدان', 2, 'M', person_hussein, 5,
        NOW(), NOW(), 1, 1)
RETURNING ROW_ID INTO person_hamdan;

-- 6) محمد (ابن حمدان)
INSERT INTO PERSONS (FST_NAME, FAMILY_ID, SEX, FATHER_ID, GENERATION,
                     CREATED, LAST_UPD, CREATED_BY, LAST_UPD_BY)
VALUES ('محمد', 2, 'M', person_hamdan, 6,
        NOW(), NOW(), 1, 1)
RETURNING ROW_ID INTO person_mohammad2;

-- 7) إسماعيل باشا (ابن محمد)
INSERT INTO PERSONS (FST_NAME, FAMILY_ID, SEX, FATHER_ID, GENERATION,
                     CREATED, LAST_UPD, CREATED_BY, LAST_UPD_BY)
VALUES ('إسماعيل باشا', 2, 'M', person_mohammad2, 7,
        NOW(), NOW(), 1, 1)
RETURNING ROW_ID INTO person_ismail_pasha;

-- 8) إبراهيم (ابن إسماعيل باشا)
INSERT INTO PERSONS (FST_NAME, FAMILY_ID, SEX, FATHER_ID, GENERATION,
                     CREATED, LAST_UPD, CREATED_BY, LAST_UPD_BY)
VALUES ('إبراهيم', 2, 'M', person_ismail_pasha, 8,
        NOW(), NOW(), 1, 1)
RETURNING ROW_ID INTO person_ibrahim;

-- 9) خليل (ابن إبراهيم)
INSERT INTO PERSONS (FST_NAME, FAMILY_ID, SEX, FATHER_ID, GENERATION,
                     CREATED, LAST_UPD, CREATED_BY, LAST_UPD_BY)
VALUES ('خليل', 2, 'M', person_ibrahim, 9,
        NOW(), NOW(), 1, 1)
RETURNING ROW_ID INTO person_khalil;

-- 10) إسماعيل (ابن خليل)
INSERT INTO PERSONS (FST_NAME, FAMILY_ID, SEX, FATHER_ID, GENERATION,
                     CREATED, LAST_UPD, CREATED_BY, LAST_UPD_BY)
VALUES ('إسماعيل', 2, 'M', person_khalil, 10,
        NOW(), NOW(), 1, 1)
RETURNING ROW_ID INTO person_ismail2;

-- 11) محمد (ابن إسماعيل)
INSERT INTO PERSONS (FST_NAME, FAMILY_ID, SEX, FATHER_ID, GENERATION,
                     CREATED, LAST_UPD, CREATED_BY, LAST_UPD_BY)
VALUES ('محمد', 2, 'M', person_ismail2, 11,
        NOW(), NOW(), 1, 1)
RETURNING ROW_ID INTO person_mohammad3;

-- 12) أمين (ابن محمد)
INSERT INTO PERSONS (FST_NAME, FAMILY_ID, SEX, FATHER_ID, GENERATION,
                     CREATED, LAST_UPD, CREATED_BY, LAST_UPD_BY)
VALUES ('أمين', 2, 'M', person_mohammad3, 12,
        NOW(), NOW(), 1, 1)
RETURNING ROW_ID INTO person_amin;

-- 13) محمود (ابن أمين)
INSERT INTO PERSONS (FST_NAME, FAMILY_ID, SEX, FATHER_ID, GENERATION,
                     CREATED, LAST_UPD, CREATED_BY, LAST_UPD_BY)
VALUES ('محمود', 2, 'M', person_amin, 13,
        NOW(), NOW(), 1, 1)
RETURNING ROW_ID INTO person_mahmoud;

-- 14) صبحي (ابن محمود)
INSERT INTO PERSONS (FST_NAME, FAMILY_ID, SEX, FATHER_ID, GENERATION,
                     CREATED, LAST_UPD, CREATED_BY, LAST_UPD_BY)
VALUES ('صبحي', 2, 'M', person_mahmoud, 14,
        NOW(), NOW(), 1, 1)
RETURNING ROW_ID INTO person_sobhi;

-- 15) واصل (ابن صبحي)
INSERT INTO PERSONS (FST_NAME, FAMILY_ID, SEX, FATHER_ID, GENERATION,
                     CREATED, LAST_UPD, CREATED_BY, LAST_UPD_BY)
VALUES ('واصل', 2, 'M', person_sobhi, 15,
        NOW(), NOW(), 1, 1)
RETURNING ROW_ID INTO person_wasil;

-- 16) وسام (ابن واصل)
INSERT INTO PERSONS (FST_NAME, FAMILY_ID, SEX, FATHER_ID, GENERATION,
                     CREATED, LAST_UPD, CREATED_BY, LAST_UPD_BY)
VALUES ('وسام', 2, 'M', person_wasil, 16,
        NOW(), NOW(), 1, 1)
RETURNING ROW_ID INTO person_wissam;

-- 17) وسيم (ابن وسام)
INSERT INTO PERSONS (FST_NAME, FAMILY_ID, SEX, FATHER_ID, GENERATION,
                     CREATED, LAST_UPD, CREATED_BY, LAST_UPD_BY)
VALUES ('وسيم', 2, 'M', person_wissam, 17,
        NOW(), NOW(), 1, 1);

-- 18) سامر (ابن وسام)
INSERT INTO PERSONS (FST_NAME, FAMILY_ID, SEX, FATHER_ID, GENERATION,
                     CREATED, LAST_UPD, CREATED_BY, LAST_UPD_BY)
VALUES ('سامر', 2, 'M', person_wissam, 17,
        NOW(), NOW(), 1, 1);

-- 19) سيما (ابن وسام)
INSERT INTO PERSONS (FST_NAME, FAMILY_ID, SEX, FATHER_ID, GENERATION,
                     CREATED, LAST_UPD, CREATED_BY, LAST_UPD_BY)
VALUES ('سيما', 2, 'F', person_wissam, 17,
        NOW(), NOW(), 1, 1);

-- 20) ماسة (ابن وسام)
INSERT INTO PERSONS (FST_NAME, FAMILY_ID, SEX, FATHER_ID, GENERATION,
                     CREATED, LAST_UPD, CREATED_BY, LAST_UPD_BY)
VALUES ('ماسة', 2, 'F', person_wissam, 17,
        NOW(), NOW(), 1, 1);

END $$;