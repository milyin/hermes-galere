# Galère

[English](README.md) · **Français** · [Русский](README.ru.md)

**Une équipe de développement logiciel autonome pour [Hermes Agent](https://github.com/NousResearch/hermes-agent).**

Vous fixez les objectifs du projet. Galère planifie le travail, répartit les tâches et veille à ce que chaque modification fasse l’objet d’une revue indépendante. Vous décidez quelles modifications intégrer.

[Guide d’installation](docs/SETUP.md) · [Conception](DESIGN.md) · [Tests](docs/TESTING.md) · [Vérifications et limites](docs/VERIFICATION.md) (en anglais)

## Installation

La version 0.1.0 utilise le gestionnaire de plugins et l’interface web d’Hermes. Prévoyez Hermes 1.0.5 ou une version ultérieure, Git, GitHub CLI (`gh`) et Codex CLI. Les essais ont été effectués sous Linux avec WSL2. La vérification sous macOS reste à faire. La publication au catalogue de Nous Research dépend d’une revue distincte.

Avec le profil par défaut d’Hermes, installez Galère directement depuis GitHub et ouvrez l’interface web.

```sh
hermes plugins install milyin/hermes-galere --enable
hermes webapp
```

Galère publie au nom d’une GitHub App. Vous approuvez son travail avec votre propre compte. [Créez l’application, autorisez l’accès au dépôt et téléchargez sa clé privée](docs/SETUP.md#2-create-and-install-a-github-app). Si Hermes vous demande de renseigner **GitHub keys**, appuyez sur Entrée pour laisser ce réglage avancé inchangé.

Ouvrez **Galère → Connect a project**. Si Galère n’apparaît pas dans la barre latérale, activez son volet **Desktop** dans Hermes Market. Saisissez l’**App ID** numérique, cliquez sur **Import .pem** et sélectionnez le fichier dans Téléchargements. Vous pouvez aussi lancer `hermes galere-import-key` sur la passerelle. Une fois la clé importée dans Hermes, vous pouvez supprimer le fichier téléchargé.

Complétez le formulaire et cliquez sur **Verify access**. Le projet reste en pause jusqu’à ce que vous décidiez de démarrer. Vérifiez l’accès aux modèles, la branche cible, le compte de l’opérateur et l’étiquette de prise en charge.

## Du ticket à la pull request

Vous ouvrez un ticket sur GitHub et lui ajoutez l’étiquette de votre installation de Galère.

> Si je me trompe en saisissant le nom du modèle pendant l’installation, j’aimerais pouvoir le corriger sans perdre mes réponses précédentes.

1. **Le gestionnaire GitHub** crée une fiche liée au ticket. Galère lance le processus prévu pour le projet dès que les conditions de démarrage sont réunies.
2. **Le développeur** reproduit le problème, corrige le programme d’installation et ouvre une pull request avec les résultats des tests.
3. **Le relecteur** teste la révision proposée. Il saisit un nom incorrect, le corrige et vérifie que les réponses précédentes ont bien été conservées. Si le test échoue, la fiche revient au développeur.
4. Vous approuvez la modification. **Le gestionnaire GitHub** enregistre votre accord et **l’agent de fusion** intègre le correctif dès que les dépendances le permettent.

Si une exécution se bloque, **le technicien** tente de la relancer et peut faire appel au **service de réparation**. Les décisions qui vous reviennent apparaissent dans l’interface web d’Hermes.

[Aperçu de l’interface](docs/CATALOG.md#webapp-gallery) avec un projet de démonstration.

## Ce que vous autorisez

Galère reprend le processus de [Hermes Kanban Workflow](https://github.com/milyin/hermes-kanban-workflow) avec son propre gestionnaire de fiches. Les profils Hermes administrent le travail. Les agents chargés du projet reçoivent des liens et utilisent directement Codex, Git et `gh`. Les spécifications et les discussions techniques restent dans les sources liées.

Dans **Cards**, vous pouvez suivre une session, dialoguer avec l’agent et rendre la main au processus automatique. **Stats** affiche les interventions par fiche et par tâche planifiée, ainsi que l’utilisation des ressources.

- Le démarrage crée des profils Hermes, installe une tâche cron dans Hermes et lance des processus pour chaque intervention. Le travail continue après la fermeture du navigateur. Les appels aux modèles peuvent être facturés.
- Les agents exécutent du code avec les droits que vous avez accordés à Codex sur la machine de la passerelle. Galère n’ajoute pas de bac à sable et ne valide pas les demandes d’autorisation à votre place. Limitez l’accès aux dépôts de confiance. Les agents peuvent publier des tickets, des commentaires, des revues, des commits et des pull requests, puis intégrer et clore les travaux approuvés.
- Hermes conserve la clé importée dans les secrets du profil par défaut. Galère n’enregistre jamais le chemin du fichier. Galère utilise des jetons temporaires limités aux dépôts concernés. Hermes et Codex contactent les fournisseurs de modèles configurés.
- Galère lit la configuration des profils via Hermes, vérifie les ressources et les processus et garde localement l’historique, les espaces de travail et les journaux. Les correctifs proposés restent dans des copies locales distinctes. La configuration du projet et la mémoire des agents de développement sont versionnées dans Git. La synchronisation facultative envoie ces données au dépôt choisi et intègre les modifications de sa branche de référence. Utilisez un dépôt privé de confiance. Galère ne transmet aucune télémétrie.

## Pourquoi « Galère » ?

Une galère, c’est un navire à rames. Et quand il faut recommencer toute une installation pour une faute de frappe, on s’exclame volontiers « Quelle galère ! ». Chez les développeurs russophones, « галера » est un surnom ironique donné aux sociétés de sous-traitance informatique.

*Laissez Galère gérer.*
