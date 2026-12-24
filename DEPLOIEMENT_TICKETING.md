# Déploiement Dokploy — Ticketing multicanal (API, manuel, e-mail)

Procédure de mise en production du ticketing et de son durcissement.
Toutes les commandes s'exécutent **sur le serveur Dokploy**, dans les conteneurs
(`docker exec …`), jamais avec le Python de l'hôte.

> Règles : aucune migration de production sans autorisation explicite ; aucune
> valeur de secret dans Git, dans un ticket ou dans une conversation.

## 1. Périmètre

| Élément | Détail |
|---|---|
| Migration | `project.0055_ticketing_channels` (commit `7f78cf2`, déjà sur `main`) |
| Version de durcissement | isolation du fil public, e-mails bruts, cache partagé, clé de chiffrement, chaîne IA — **aucune nouvelle migration** |
| Services à redéployer | `devflowweb`, `devflowcelery`, `devflowbeat` (même image) |
| Dépendances | inchangées (`cryptography`, `redis`, `hiredis`, `celery`, `anthropic` déjà dans `requirements.txt`) |

`0055` est purement additive : 3 colonnes sur `project_ticket` (`source`,
`created_by_id`, `mailbox_id`), 2 tables (`TicketMailbox`, `TicketEmailMessage`),
index et contraintes. Pas de réécriture de table, pas de migration de données.

## 2. Vérifications avant déploiement (lecture seule)

```bash
docker exec devflowweb python manage.py showmigrations project | tail -4
```

```bash
docker exec devflowweb python manage.py migrate --plan
```

- `[X] 0055_ticketing_channels` : le schéma est à jour, passer directement au §5.
- `[ ] 0055_ticketing_channels` : la migration reste à appliquer (§5). Si le
  commit déployé est `7f78cf2` ou plus récent, les pages Tickets répondent en
  erreur 500 d'ici là (le conteneur web **ne lance pas** `migrate` au démarrage).

```bash
docker ps --format '{{.Names}}\t{{.Status}}' | grep -E 'devflow(web|celery|beat|db)|redis'
```

## 3. Variables d'environnement (Dokploy → Environment)

Les trois services lisent le même `.env` : une seule saisie suffit.

| Variable | Rôle | Obligatoire |
|---|---|---|
| `TICKETING_ENCRYPTION_KEY` | Clé de chiffrement des secrets du ticketing (applications, IMAP, SMTP, webhooks) et des jetons de conversation | **Oui** |
| `TICKETING_ENCRYPTION_KEYS_OLD` | Anciennes clés, séparées par des virgules, acceptées en lecture pendant une rotation | Non (vide) |
| `SITE_URL` | Adresse publique de DevFlow (`https://…`). Sans elle, l'accusé de réception ne contient ni lien ni code de suivi (§12.5) | **Oui** pour le suivi par le déclarant |
| `REDIS_URL` | Déjà fourni par `docker-compose.yml` ; sert aussi au cache partagé (base Redis n° 1) | Déjà en place |
| `CACHE_URL` | Remplace l'emplacement du cache (ex. Redis dédié) | Non |
| `AI_FALLBACK_CHAIN` | Ordre des fournisseurs IA, défaut `deepseek,openai,anthropic,local` | Non |
| `DEEPSEEK_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` | Un fournisseur sans clé est ignoré ; aucune clé ⇒ heuristiques | Au moins une recommandée |
| `FLOWER_USER`, `FLOWER_PASSWORD` | Sans elles, Flower démarre avec les identifiants par défaut du dépôt | **Oui** |
| `TICKET_MAX_ATTACHMENT_MB`, `TICKET_MAIL_MAX_MB` | Limites (défaut 20 et 25 Mo) | Non |
| `TICKET_REMINDER_STALE_HOURS`, `TICKET_REMINDER_REPEAT_HOURS` | Relance des tickets sans activité : délai, puis fréquence en heures (défaut 24 et 24 ; délai à 0 = désactivée) | Non |

### Bloc à coller dans Dokploy

Compléter les lignes `À_REMPLACER`, sans dupliquer une variable déjà présente : **la dernière ligne l'emporte**, un doublon
vide efface donc une clé valide.

```dotenv
SITE_URL=https://flow.datarium-dev.com
TICKETING_ENCRYPTION_KEY=À_REMPLACER
DEEPSEEK_API_KEY=À_REMPLACER
AI_FALLBACK_CHAIN=deepseek,openai,anthropic,local
FLOWER_USER=devflow-admin
FLOWER_PASSWORD=À_REMPLACER
TICKET_MAX_ATTACHMENT_MB=20
TICKET_MAIL_MAX_MB=25
TICKET_REMINDER_STALE_HOURS=24
TICKET_REMINDER_REPEAT_HOURS=24
```

- `SITE_URL` : l'adresse ouverte par les utilisateurs, sans `/` final ; la corriger si le domaine est différent.
- Ne pas ajouter `REDIS_URL` (fixée par `docker-compose.yml`), `CACHE_URL` ni `TICKETING_ENCRYPTION_KEYS_OLD` (rotation seulement).
- `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` : uniquement si ces fournisseurs servent de secours.
- `FLOWER_PASSWORD` : lettres et chiffres seulement (`openssl rand -hex 24`), la valeur passe dans une ligne de commande.
- **Avant la version de décembre 2026**, `TICKET_MAX_ATTACHMENT_MB=` ou `TICKET_MAIL_MAX_MB=` laissée vide empêche
  l'application de démarrer : donner la valeur ou supprimer la ligne.

### Générer `TICKETING_ENCRYPTION_KEY`

Sur le serveur, dans un terminal privé :

```bash
openssl rand -base64 48
```

Coller la valeur directement dans l'environnement Dokploy, la conserver dans le
coffre de mots de passe de l'équipe, ne la copier nulle part ailleurs.

Comportement :

- sans cette variable, la clé est dérivée de `SECRET_KEY` (état actuel de la
  production) : changer `SECRET_KEY` rendrait tous les secrets illisibles ;
- l'introduire ne casse rien : les secrets et jetons de conversation existants
  restent lisibles (repli sur la clé dérivée de `SECRET_KEY`), les nouveaux sont
  chiffrés avec la clé dédiée ;
- **rotation** : placer l'ancienne valeur dans `TICKETING_ENCRYPTION_KEYS_OLD`,
  la nouvelle dans `TICKETING_ENCRYPTION_KEY`, redéployer, rechiffrer (§7), puis
  retirer l'ancienne une fois les conversations e-mail en cours closes.

Réseau sortant requis pour le canal e-mail : 993/143 (IMAP), 465/587 (SMTP).

## 4. Sauvegarde PostgreSQL (obligatoire avant toute migration)

Aucune sauvegarde automatique n'est définie dans `docker-compose.yml`.

```bash
mkdir -p /root/backups && docker exec devflowdb sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > /root/backups/devflow_$(date +%F_%H%M).dump
```

Contrôler que l'archive est lisible et non vide :

```bash
ls -lh /root/backups/ | tail -3
```

```bash
docker exec -i devflowdb pg_restore -l < "$(ls -t /root/backups/devflow_*.dump | head -1)" | grep -c 'TABLE DATA'
```

Copier l'archive hors du serveur. Les fichiers (`media_volume`, MinIO) ne sont
pas touchés par cette version.

## 5. Déploiement

1. Renseigner les variables du §3 dans Dokploy.
2. Sauvegarde du §4.
3. Déployer `main` (Dokploy → Deploy). L'image reconstruit le frontend et installe
   les dépendances.
4. Migration, **sur autorisation explicite uniquement**, immédiatement après le
   démarrage du nouveau conteneur :

```bash
docker exec -it devflowweb python manage.py migrate
```

5. Redémarrer les workers pour qu'ils chargent le nouveau code et les variables :

```bash
docker restart devflowcelery devflowbeat
```

Ordre « code puis migration » : avec l'ancien code sur le nouveau schéma, la
création de tickets échouerait (colonne `source` obligatoire, inconnue de
l'ancien code). Entre les étapes 3 et 4, seules les pages Tickets sont en erreur.

## 6. Contrôles après déploiement

```bash
docker exec devflowweb python manage.py showmigrations project | tail -3
```

```bash
docker exec devflowweb python manage.py ticketing_reencrypt_secrets --dry-run
```

Attendu : `N secret(s) lisible(s), 0 illisible(s).` (lecture seule).

```bash
docker exec devflowweb python manage.py shell -c "from django.conf import settings; print(settings.CACHES['default']['BACKEND'])"
```

Attendu : `django.core.cache.backends.redis.RedisCache`.

```bash
docker exec devflowcelery celery -A ProjectFlow.celery:app inspect ping
```

```bash
docker logs --tail 40 devflowbeat
```

Puis, dans l'application : liste `/app/tickets`, création manuelle d'un ticket,
« Tester la connexion » d'une boîte e-mail, envoi d'un e-mail de test et réponse
de l'agent.

## 7. Rechiffrement des secrets (optionnel, modifie des données)

À lancer seulement une fois la version validée, sur autorisation explicite :

```bash
docker exec devflowweb python manage.py ticketing_reencrypt_secrets
```

La commande est idempotente et n'affiche aucune valeur. Tant qu'elle n'a pas été
lancée, un retour à la version précédente reste immédiat.

## 8. Retour arrière

### Application

Dokploy → redéployer le commit précédent, puis :

```bash
docker restart devflowcelery devflowbeat
```

- Cette version n'ajoute aucune migration : revenir au commit `8c0ffda` ne
  demande aucune action en base.
- Si le rechiffrement du §7 a été exécuté, l'ancienne version (qui ignore
  `TICKETING_ENCRYPTION_KEY`) ne lirait plus les secrets. Avant de revenir en
  arrière : déplacer la valeur de `TICKETING_ENCRYPTION_KEY` dans
  `TICKETING_ENCRYPTION_KEYS_OLD`, vider `TICKETING_ENCRYPTION_KEY`, redéployer,
  relancer la commande du §7 (rechiffre avec la clé dérivée de `SECRET_KEY`).

### Base de données

Uniquement pour annuler `0055` (retour au commit `8cf2daa`), sur autorisation
explicite. Arrêter d'abord les traitements de fond :

```bash
docker stop devflowcelery devflowbeat
```

Option A — migration inverse, à lancer **avant** de redéployer l'ancien commit
(seul le code actuel sait l'annuler). Elle supprime les boîtes e-mail, le journal
des e-mails et les colonnes `source`, `created_by`, `mailbox` ; les tickets sont
conservés :

```bash
docker exec -it devflowweb python manage.py migrate project 0054
```

Option B — restauration complète de la sauvegarde du §4 (perd tout ce qui a été
écrit depuis), conteneur web arrêté (`docker stop devflowweb`) :

```bash
docker exec -i devflowdb sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner' < /root/backups/devflow_AAAA-MM-JJ_HHMM.dump
```

Redéployer ensuite le commit correspondant au schéma restauré.

## 9. Supervision

| Signal | Où le voir | Action |
|---|---|---|
| `unreadable secret … (TICKETING_ENCRYPTION_KEY ?)` | `docker logs devflowweb` | Clé modifiée ou absente : restaurer la valeur ou la placer dans `…_KEYS_OLD` |
| Boîte en échec (3 relèves consécutives) | Notification aux administrateurs support, page Canaux e-mail | Vérifier identifiants IMAP, pare-feu |
| E-mails `DEAD` / `REJECTED` | Page Canaux e-mail → historique | Retraiter depuis l'interface |
| Webhooks `DEAD` | Applications → livraisons | Relance manuelle après correction côté client |
| File Celery | Flower, `celery inspect active` | Relèves toutes les 2 min, reprises toutes les 10 min |
| Redis indisponible | 500 sur les actions limitées en débit, relèves sautées | Redis porte désormais broker, Channels **et** cache |

## 10. Points d'attention connus

- PostgreSQL est publié sur le port hôte `5438` : le filtrer au pare-feu ou
  retirer la publication.
- La protection anti-rejeu HMAC, les quotas d'application et les verrous de
  relève reposaient sur un cache par processus ; ils sont effectifs entre
  workers uniquement avec le cache Redis (§6).
- Pas de limitation spécifique des échecs d'authentification de l'API
  d'intégration (secrets aléatoires de 256 bits) ; à ajouter au niveau du proxy
  si nécessaire.

## 11. Mise à jour « pilotage, timesheets, collecte sans API » (novembre 2026)

Migrations à appliquer (sauvegarde PostgreSQL d'abord, §4) : `0056_tracking_sheet`, `0057_ticketing_public_intake`
(additives) et `0058_sync_task_spent_hours` (données uniquement : rattache chaque saisie de temps portant sur une tâche
au projet de cette tâche, puis relève `Task.spent_hours` jusqu'à la somme des saisies — jamais à la baisse).
Le conteneur `devflowweb` **ne lance pas `migrate`** au démarrage : à exécuter explicitement, avec autorisation.

Effet attendu après `0058` : les heures saisies dans les timesheets (tâches et activités hors tâche) apparaissent dans
les fiches projet (temps passé, heures saisies, coût réel valorisé au TJM, reste à faire), le tableau de bord et le Pilotage.

```bash
docker exec devflowweb python manage.py showmigrations project | tail -4      # lecture seule
docker exec devflowweb python manage.py migrate project                         # après sauvegarde
docker restart devflowcelery devflowbeat                                        # nouvelle tâche tracking-alert-sweep
```

Le `collectstatic` du démarrage publie `static/support/devflow-widget.js` et `devflow-intake.js`.
Nouvelles variables facultatives : `TICKETING_AUTH_FAILURE_LIMIT` (10), `TICKETING_AUTH_FAILURE_WINDOW` (900 s),
`TICKETING_TRUSTED_PROXIES` (1 = Traefik ; l'IP client est lue dans `X-Forwarded-For` après ce nombre de proxys).

### Vérifications en lecture seule

```bash
docker exec devflowweb python manage.py shell -c "from django.conf import settings as s; print(s.CACHES['default']['BACKEND'])"   # RedisCache attendu
docker exec devflowcelery celery -A ProjectFlow.celery:app inspect ping                                                           # worker vivant
docker logs --tail 20 devflowbeat | grep -i "scheduler\|sending"                                                                  # beat actif
docker exec devflowweb sh -c 'for v in TICKETING_ENCRYPTION_KEY REDIS_URL DEEPSEEK_API_KEY; do [ -n "$(printenv $v)" ] && echo "$v: défini" || echo "$v: ABSENT"; done'
ss -tlnp | grep 5438                                                                                                              # exposition PostgreSQL
```

### Fermer l'exposition publique de PostgreSQL (port 5438)

Constat (14/11/2026) : le port 5438 accepte les connexions depuis Internet. L'application, Celery et beat utilisent le réseau
Docker interne (`devflowdb:5432`) et ne dépendent pas de ce port. Avant de le fermer, vérifier qui s'y connecte :

```bash
docker exec devflowdb psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "select client_addr, usename, application_name from pg_stat_activity where client_addr is not null;"
```

Si seuls des accès d'administration ponctuels l'utilisent, restreindre la publication à l'hôte (accès conservé via tunnel SSH) :

```yaml
    ports:
      - "127.0.0.1:5438:5432"   # au lieu de "5438:5432"
```

puis `ssh -L 5438:127.0.0.1:5438 <serveur>` pour un client local. Alternative sans redéploiement : règle de pare-feu (ufw/iptables
`DOCKER-USER`) n'autorisant 5438 qu'aux IP d'administration.

## 12. Mise en service de `support@kaydangroupe.com` (décembre 2026)

Chaque e-mail reçu devient un ticket affecté à l'équipe compétente : règles de l'administrateur, puis classement du
contenu, sinon file de tri. L'expéditeur reçoit un accusé avec sa référence, puis un e-mail aux étapes utiles (§12.5) ;
ses réponses complètent le même ticket.

### 12.1 Déploiement

| Élément | Détail |
|---|---|
| Migration | `project.0062_ticketing_email_routing` — additive : 5 colonnes et 1 index sur `project_ticket`, 9 colonnes sur les boîtes, 2 sur les règles. Aucune donnée modifiée |
| Dépendances | Inchangées |
| Variables | `SITE_URL` (prérequis du suivi public), deux facultatives (`TICKET_REMINDER_…`, §3). `TICKETING_ENCRYPTION_KEY` doit être en place **avant** de saisir le secret de la boîte |
| Effet immédiat | Boîtes déjà actives : le déclarant est prévenu des changements de statut (décochable par boîte). Tickets ouverts déjà sans activité : une notification groupée par personne à la première relance |
| Réseau sortant | 993 (`outlook.office365.com`), 587 (`smtp.office365.com`), 443 (`login.microsoftonline.com`) |

`devflowweb` **ne lance pas `migrate`** au démarrage : entre le déploiement et la migration, les pages Tickets sont en
erreur 500 et la relève échoue. Sauvegarde PostgreSQL (§4), déploiement, puis aussitôt :

```bash
docker exec devflowweb python manage.py showmigrations project | tail -8
```

```bash
docker exec -it devflowweb python manage.py migrate project
```

```bash
docker restart devflowcelery devflowbeat
```

`migrate` applique aussi les migrations antérieures encore en attente (`0056` à `0061`) : les lire dans la première
commande avant de lancer la seconde. Sans redémarrage, `devflowcelery` (relève, classement, envois) et `devflowbeat`
(déclenchement toutes les 2 min) gardent l'ancien code.

### 12.2 Microsoft 365 (administrateur du locataire, une seule fois)

Constat (DNS public, 24/12/2026) : la messagerie de `kaydangroupe.com` est hébergée par **Microsoft 365**
(MX `kaydangroupe-com.mail.protection.outlook.com`). Microsoft y refuse la lecture IMAP par mot de passe, y compris les
mots de passe d'application : DevFlow s'y connecte avec une application Microsoft Entra (OAuth2).

> **Piège** : `imap.kaydangroupe.com` et `smtp.kaydangroupe.com` pointent encore vers l'ancien hébergeur (LWS). Ne pas
> les utiliser.

1. **Boîte** : `support@kaydangroupe.com` doit être une vraie boîte (utilisateur ou partagée), pas une liste de
   distribution ni un simple alias.
2. **Application** — [entra.microsoft.com](https://entra.microsoft.com) → *App registrations* → *New registration*
   (nom « DevFlow Support », un seul locataire, sans URI de redirection). Noter l'**ID d'application (client)** et
   l'**ID de l'annuaire (locataire)**.
3. **Autorisations** — *API permissions* → *Add a permission* → *APIs my organization uses* → *Office 365 Exchange
   Online* → *Application permissions* → `IMAP.AccessAsApp` et `SMTP.SendAsApp` → **Grant admin consent**.
4. **Secret** — *Certificates & secrets* → *New client secret*. Copier la **valeur** (pas l'identifiant), affichée une
   seule fois ; noter l'échéance dans l'agenda de l'équipe (la relève s'arrête à l'expiration, avec une alerte dans DevFlow).
5. **Accès limité à cette boîte** — dans Exchange Online PowerShell. `<OBJECT_ID>` est l'*Object ID* de l'**application
   d'entreprise** (*Enterprise applications* → DevFlow Support), différent de celui de l'inscription :

```powershell
Install-Module -Name ExchangeOnlineManagement
Connect-ExchangeOnline
New-ServicePrincipal -AppId <ID_APPLICATION> -ObjectId <OBJECT_ID> -DisplayName "DevFlow Support"
Add-MailboxPermission -Identity "support@kaydangroupe.com" -User <OBJECT_ID> -AccessRights FullAccess
Add-RecipientPermission -Identity "support@kaydangroupe.com" -Trustee <OBJECT_ID> -AccessRights SendAs
Set-CASMailbox -Identity "support@kaydangroupe.com" -SmtpClientAuthenticationDisabled $false -ImapEnabled $true
```

La dernière ligne active l'envoi SMTP authentifié et l'IMAP pour cette seule boîte. Les droits peuvent mettre plusieurs
minutes à s'appliquer.

### 12.3 Paramètres à saisir dans DevFlow

Préparer d'abord **Support → Applications** (une application interne « Support Kaydan », avec son équipe par défaut et sa
politique SLA) et **Équipes** : le nom et la **description** de chaque équipe (« Factures, avoirs, règlements ») servent
au classement. Si l'application déclare des équipes, seules celles-ci sont proposées.

Puis **Support → Canaux e-mail → Nouvelle boîte** (droit `ticket.admin`) :

| Champ | Valeur |
|---|---|
| Adresse de support | `support@kaydangroupe.com` |
| Réception | IMAP |
| Connexion au serveur | Microsoft 365 (OAuth2) — remplit les serveurs ci-dessous |
| ID de l'annuaire, ID d'application, secret client | §12.2. **À saisir soi-même dans ce formulaire** : jamais dans une conversation ou un ticket |
| IMAP | `outlook.office365.com`, 993, SSL/TLS, dossier `INBOX` ; « Boîte à lire » vide = adresse de support |
| SMTP | `smtp.office365.com`, 587, STARTTLS |
| File de tri | Équipe qui répartit les demandes incertaines |
| Classer par IA | Voir §12.4 |
| Importer aussi les messages déjà présents | Laisser décoché : seuls les messages reçus après la création deviennent des tickets |

Enregistrer, puis **Tester la connexion** : IMAP et SMTP doivent être verts.

| Message | Cause |
|---|---|
| `AADSTS7000215` | L'identifiant du secret a été copié au lieu de sa valeur |
| `AADSTS7000222` | Secret expiré |
| `AADSTS700016`, `AADSTS90002` | ID d'application ou de locataire erroné |
| « Microsoft 365 a refusé l'accès à la boîte » | Consentement administrateur manquant, ou étape 5 non faite (vérifier l'Object ID) |
| SMTP `535 5.7.139` | Envoi SMTP authentifié désactivé pour la boîte ou le locataire, ou droit SendAs manquant |

Si l'envoi SMTP reste bloqué, laisser le serveur SMTP vide : les accusés et réponses partent de la messagerie de DevFlow,
avec « Répondre à » = `support@kaydangroupe.com`.

Règles : **Support → Routage & SLA → Règle**. Mots-clés (`factur*, avoir, bon de commande`) et/ou expéditeurs
(`client.com`) et/ou catégorie → équipe. La catégorie est déduite du contenu (accès, incident, anomalie, évolution) ; un
e-mail non reconnu garde la catégorie par défaut de la boîte et suit quand même les règles. La première règle applicable l'emporte, par ordre croissant : une règle sans aucun critère
capte tout ce qui la suit et rend le classement inutile.

### 12.4 Classement par IA : décision à prendre

Activé, il envoie à un **service externe** (premier fournisseur configuré de `AI_FALLBACK_CHAIN`, DeepSeek par défaut)
l'objet et les 3 000 premiers caractères des e-mails qu'aucune règle ne couvre. Adresses, liens, téléphones et longs
numéros sont masqués ; les noms et le reste du texte ne le sont pas. Les pièces jointes ne partent jamais. Le fournisseur
réellement utilisé est affiché sur la carte de la boîte.

- **Désactiver** : décocher « Classer par IA » dans la boîte. Le classement devient local (mots communs avec les équipes).
- Une boîte créée avant cette version reste sans IA tant que la case n'est pas cochée.
- Garde-fous : le modèle ne peut choisir que parmi les équipes proposées de l'espace, sa réponse est revérifiée par le
  serveur, jamais de priorité P1 automatique, file de tri sous le seuil de confiance (70 % par défaut).
- Panne, quota atteint, réponse illisible : classement local ; le ticket est toujours créé.

### 12.5 Suivi du déclarant et relances

**E-mails au déclarant** — un seul par étape, dans le même fil : prise en charge, réponse publique d'un agent, réouverture
par le support, résolution, annulation. La note saisie par l'agent part dans le même message que le nouveau statut. Rien
n'est envoyé pour la qualification, l'affectation, l'escalade, la création d'une tâche ou une note interne, ni en retour
d'un e-mail reçu (pas de boucle avec un répondeur). Quatre e-mails de statut au plus par ticket et par heure. Réglage
« Prévenir le déclarant » de la boîte ; décoché, seules les réponses et notes des agents partent.

**Page de suivi** — `/support/suivi/`, sans compte. L'accusé de réception donne le lien et un code propre au ticket ; la
référence et le code sont demandés à chaque visite. Le déclarant y voit le statut, les échanges et fichiers publics, et peut
répondre avec 3 pièces jointes au plus : sa réponse rouvre un ticket résolu et prévient l'agent, sans e-mail en retour.
Jamais affichés : notes internes, nom des agents, équipe, priorité, motifs. Un ticket clôturé reste consultable.
Les formulaires publics (`/support/app/…/`) offrent le même suivi.

- Seule l'empreinte du code est conservée : un code perdu ne peut pas être retrouvé. Le déclarant peut toujours répondre à l'e-mail.
- Demandes reçues avant cette version, ou sans `SITE_URL` : pas de code, donc pas de suivi en ligne.
- Limites sur 10 minutes : 10 codes erronés par adresse IP sur une même référence (50 au total), 120 consultations et
  10 réponses par ticket. Les consultations valides ne bloquent pas les collègues derrière la même adresse IP.
- La purge des données personnelles, la désactivation de la boîte ou la suspension de l'application coupent l'accès.

**Relance interne** — chaque heure (`ticket-stale-reminders`), aux heures de service de la politique SLA, pour les tickets
ouverts sans activité depuis 24 h, hors « En attente ». Notification dans DevFlow à l'agent, sinon au responsable de
l'équipe, sinon au propriétaire de l'espace : une seule par personne, même pour plusieurs tickets.

### 12.6 Recette avant de communiquer l'adresse

1. Écrire depuis une adresse personnelle : le ticket apparaît en 2 minutes environ, dans la bonne équipe, et l'accusé arrive.
2. Répondre à l'accusé : le message s'ajoute au même ticket. Ouvrir ensuite le lien de suivi avec le code de l'accusé, y
   envoyer une réponse : elle apparaît sur la fiche du ticket.
3. Envoyer un message vague : il apparaît dans **Tickets → Affectation : À trier** ; choisir l'équipe depuis la fiche.
4. Répondre depuis DevFlow, puis résoudre avec une note : l'expéditeur reçoit deux e-mails, sans information interne.
5. **Canaux e-mail → Messages** : aucun message « Rejeté » inattendu.

À savoir : seul le dossier configuré est lu, donc un message classé par Microsoft en *Courrier indésirable* ne crée pas de
ticket. Limites par expéditeur : 10 nouveaux tickets et 5 accusés par heure. L'application a un quota journalier de tickets.

### 12.7 Surveillance et retour arrière

Trois relèves en échec notifient le propriétaire de l'espace et le responsable de l'équipe par défaut ; l'erreur est
affichée sur la carte de la boîte. Arrêt immédiat sans déploiement : décocher « Boîte active » (les messages restent dans
Outlook et seront relevés à la réactivation).

Pour revenir au code précédent, annuler la migration **avant** de le redéployer (l'ancien code ne sait pas créer de ticket
avec les nouvelles colonnes obligatoires) :

```bash
docker stop devflowcelery devflowbeat
```

```bash
docker exec -it devflowweb python manage.py migrate project 0061
```

Cela supprime les réglages Microsoft 365, les mots-clés des règles et les raisons d'affectation ; tickets, messages et
équipes sont conservés.
